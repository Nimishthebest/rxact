"""Turn a TimeSpec into date windows the compiler can put in a WHERE clause.

What goes in:   a TimeSpec and a SQL expression for the "anchor" (the latest date in the data)
What comes out: the current window and, if compare_to is set, the previous window. Each window
                is a pair of SQL date expressions (lo, hi), both inclusive; either can be None
                (open-ended: "since 2025-01-01").
Who calls it:   compile.py

Rules
- Fixed dates (start/end) become date literals. Comparison windows are calculated here in Python,
  calendar-aware: Q2 2026 -> Q1 2026, H2 2025 -> H1 2025 (shift by whole months when the window
  is whole months; otherwise shift by its length in days).
- Relative windows (last_n, period_to_date) stay as SQL on the anchor, e.g.
  last 8 weeks = anchor - 8 weeks + 1 day .. anchor. The anchor is MAX(time column) of the data,
  never today's date, so the same question gives the same answer in every eval run.
"""

from __future__ import annotations

import calendar
from datetime import date, timedelta

from pharmasql.semantic.query import TimeSpec

Window = tuple[str | None, str | None]

# Interval used for one step of each unit. Quarters are written as months (portable SQL).
_UNIT = {"day": (1, "DAY"), "week": (1, "WEEK"), "month": (1, "MONTH"),
         "quarter": (3, "MONTH"), "year": (1, "YEAR")}
_PTD_UNIT = {"ytd": "year", "qtd": "quarter", "mtd": "month"}


class WindowError(ValueError):
    pass


def resolve_windows(spec: TimeSpec | None, anchor: str) -> tuple[Window | None, Window | None]:
    """(current, previous). current is None when there is no time filter."""
    if spec is None:
        return None, None
    if spec.start is not None or spec.end is not None:
        return _fixed(spec)
    if spec.last_n is not None:
        n, unit = _UNIT[spec.last_n_unit]
        size = f"INTERVAL {n * spec.last_n} {unit}"
        current = (f"CAST({anchor} - {size} + INTERVAL 1 DAY AS DATE)", anchor)
        step = size if spec.compare_to == "previous_period" else "INTERVAL 1 YEAR"
        return current, (_shift_sql(current, step) if spec.compare_to else None)
    if spec.period_to_date is not None:
        unit = _PTD_UNIT[spec.period_to_date]
        current = (f"CAST(DATE_TRUNC('{unit}', {anchor}) AS DATE)", anchor)
        n, sql_unit = _UNIT[unit]
        step = f"INTERVAL {n} {sql_unit}" if spec.compare_to == "previous_period" else "INTERVAL 1 YEAR"
        return current, (_shift_sql(current, step) if spec.compare_to else None)
    return None, None  # grain only: group by time over all data


def _shift_sql(window: Window, interval: str) -> Window:
    lo, hi = window
    return f"CAST({lo} - {interval} AS DATE)", f"CAST({hi} - {interval} AS DATE)"


def _fixed(spec: TimeSpec) -> tuple[Window, Window | None]:
    current = (_lit(spec.start), _lit(spec.end))
    if not spec.compare_to:
        return current, None
    if spec.start is None or spec.end is None:
        raise WindowError("compare_to needs both a start and an end date")
    if spec.compare_to == "same_period_last_year":
        prev = (_add_months(spec.start, -12), _add_months(spec.end, -12, keep_month_end=True))
    else:
        prev = previous_period(spec.start, spec.end)
    return current, (_lit(prev[0]), _lit(prev[1]))


def previous_period(start: date, end: date) -> tuple[date, date]:
    """The window of the same size just before [start, end]."""
    if start.day == 1 and _is_month_end(end):
        months = (end.year * 12 + end.month) - (start.year * 12 + start.month) + 1
        return _add_months(start, -months), start - timedelta(days=1)
    length = (end - start).days + 1
    return start - timedelta(days=length), start - timedelta(days=1)


def _is_month_end(d: date) -> bool:
    return d.day == calendar.monthrange(d.year, d.month)[1]


def _add_months(d: date, months: int, keep_month_end: bool = False) -> date:
    y, m = divmod(d.year * 12 + d.month - 1 + months, 12)
    last = calendar.monthrange(y, m + 1)[1]
    day = last if keep_month_end and _is_month_end(d) else min(d.day, last)
    return date(y, m + 1, day)


def _lit(d: date | None) -> str | None:
    return None if d is None else f"DATE '{d.isoformat()}'"
