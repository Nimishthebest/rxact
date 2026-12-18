"""Write the final answer: question + interpretation + result table -> a short plain-English answer.

What goes in:   the question and one Section per part (its query + result table), the semantic layer
What comes out: answer text
Who calls it:   Assistant.ask() (and later the LangGraph pipeline)

Rules that keep the answer honest:
- Numbers are FORMATTED IN PYTHON before the model sees them (0.3451 -> 34.5%, 12345 -> 12,345),
  using each metric's format from the layer, so the model copies numbers instead of doing maths.
- The interpretation (metrics, breakdowns, filters, period) is written out deterministically and
  the model must state it as assumptions, e.g. "all products" or "full data period".
- An empty result never reaches the model: a fixed message says nothing matched, so nothing is invented.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from decimal import Decimal

from langchain_core.messages import HumanMessage, SystemMessage

from pharmasql.evals.compare import QueryResult
from pharmasql.semantic.models import SemanticLayer
from pharmasql.semantic.query import SemanticQuery

MAX_ROWS_IN_PROMPT = 50

SYSTEM = """\
You answer business questions about pharma commercial data, for a commercial analytics audience.
You are given the question, how it was interpreted, and the result table from the database.

Rules
- Use ONLY numbers that appear in the result table, exactly as formatted there. Do not calculate new
  numbers except simple differences or rankings that are obvious from the table.
- Start with the direct answer in one sentence.
- If the result table has 10 rows or fewer, mention EVERY row, in the table's order (a short list
  is fine): the user asked for the whole breakdown. For longer tables give the top and bottom few,
  and use the "Summary of all rows" line for totals and ranges.
- The table is complete for answering. Never tell the user that data is missing, cut off or only
  partly visible. If rows were left out for length, say "the full list has N rows" instead.
- If a metric has a definition under "Definitions", explain what it means in one short clause when
  it is derived, a ratio, or easy to misread (for example 30-day equivalents, market share).
- State the assumptions from the interpretation that the user did not say themselves: the period
  used (especially "all data" when no period was given), and "all products" when no product was named.
  If the interpretation lists "Assumption:" lines, state the ones that matter for the answer.
- A value between 0 and 1 in a column named like share, rate, mix or pct may be written as a
  percentage (0.202 -> 20.2%).
- Data coverage: mention it only when whole months of the requested period have no data (for
  example a "2026" question when data ends in June). Weekly data whose last week ends a few days
  before a month or quarter end covers that period fully; do not mention those days.
- If "Weekly data points per period" is given and the counts differ, periods with more weeks look
  bigger: say so before calling such a period a peak or dip. If it is not given, do not mention
  weeks at all, and never guess how many weeks a period has.
- Columns ending in _per_week are each period's total divided by its weekly data points: when
  periods have different numbers of weeks, describe the trend with them, not with the totals.
- A "Change check" line counts rises and falls over ALL rows: use it for statements such as
  "TRx rose in all 20 territories".
- "Supporting analysis" sections were fetched automatically to add context (shares, mix, rates,
  formulary access). Answer the question directly first, then use them for at most two points,
  saying what each shows. Never let them replace the direct answer.
- Do not guess causes or give recommendations unless the question asks for them.
- Plain text, no headings, no tables. Keep it under 150 words (up to 220 when listing every row)."""


def describe_query(query: SemanticQuery, layer: SemanticLayer, data_range: str) -> str:
    """The interpretation in words, e.g. 'Metrics: NBRx | By: region | Filters: ... | Period: ...'."""
    labels = [layer.metric(m).label or m for m in query.metrics]
    parts = [f"Metrics: {', '.join(labels)}"]
    if query.dimensions:
        parts.append(f"Broken down by: {', '.join(query.dimensions)}")
    if query.filters:
        parts.append("Filters: " + "; ".join(f"{f.dimension} {f.op} {f.value}" for f in query.filters))
    t = query.time
    if t is None or not (t.start or t.end or t.last_n or t.period_to_date):
        period = f"all data ({data_range})"
    elif t.last_n:
        period = f"last {t.last_n} {t.last_n_unit}(s) of data"
    elif t.period_to_date:
        period = f"{t.period_to_date.upper()} up to the latest data"
    else:
        period = f"{t.start or 'start of data'} to {t.end or 'end of data'}"
    parts.append(f"Period: {period}")
    if t and t.grain:
        parts.append(f"Grouped by {t.grain}")
    if t and t.compare_to:
        parts.append(f"Compared with: {t.compare_to.replace('_', ' ')}")
    if query.limit:
        parts.append(f"Top {query.limit}")
    definitions = [f"- {layer.metric(m).label or m}: {' '.join(layer.metric(m).description.split())}"
                   for m in query.metrics if layer.metric(m).description]
    if definitions:
        parts.append("Definitions:\n" + "\n".join(definitions))
    return "\n".join(parts)


def _percent_columns(query: SemanticQuery, layer: SemanticLayer) -> set[str]:
    cols = set()
    for m in query.metrics:
        if layer.metric(m).format == "percent":
            cols |= {m, f"{m}_previous", f"{m}_change"}
        cols.add(f"{m}_change_pct")
    return cols


def format_value(value, percent: bool = False) -> str:
    if value is None:
        return "-"
    if isinstance(value, dt.datetime) and value.time() == dt.time(0):
        value = value.date()
    if isinstance(value, (dt.date, str, bool)):
        return str(value)
    if isinstance(value, (int, float, Decimal)):
        v = float(value)
        if percent:
            return f"{v * 100:.1f}%"
        if v.is_integer():
            return f"{int(v):,}"
        return f"{v:.3f}" if abs(v) < 1 else f"{v:,.1f}"  # keep precision on small ratios (0.202)
    return str(value)


def format_table(result: QueryResult, query: SemanticQuery | None, layer: SemanticLayer,
                 max_rows: int = MAX_ROWS_IN_PROMPT) -> str:
    """query is None for fallback results: no metric labels or formats to apply."""
    percent = _percent_columns(query, layer) if query else set()
    header = []
    for c in result.columns:
        if query and c in query.metrics and layer.metric(c).label:
            header.append(f"{c} ({layer.metric(c).label})")
        else:
            header.append(c)
    rows, note = ranked_rows(result, query)
    lines = ([note] if note else []) + [" | ".join(header)]
    for row in rows[:max_rows]:
        lines.append(" | ".join(format_value(v, c in percent) for c, v in zip(result.columns, row)))
    if len(rows) > max_rows:
        lines.append(f"(Shortened for length: the first {max_rows} of {len(rows)} rows are listed. The summary "
                     f"below covers every row: describe the whole result from it, and do not mention the shortening.)")
        lines.append(summarise_rows(result, percent))
    if check := change_check(result, query):
        lines.append(check)
    return "\n".join(lines)


def change_check(result: QueryResult, query: SemanticQuery | None) -> str | None:
    """'(Change check over all 20 rows: trx_change rose in 20, fell in 0, unchanged in 0.)'
    Counted in code over every row, so 'grew in all 20 territories' is a fact, not a guess."""
    if query is None or not (query.time and query.time.compare_to) or len(result.rows) < 2:
        return None
    checks = []
    for i, col in enumerate(result.columns):
        if col.endswith("_change"):
            values = [r[i] for r in result.rows if r[i] is not None]
            up, down = sum(v > 0 for v in values), sum(v < 0 for v in values)
            checks.append(f"{col} rose in {up}, fell in {down}, unchanged in {len(values) - up - down}")
    return f"(Change check over all {len(result.rows)} rows: {'; '.join(checks)}.)" if checks else None


def ranked_rows(result: QueryResult, query: SemanticQuery | None) -> tuple[list[tuple], str | None]:
    """A breakdown with no requested order and no time series is sorted by its first metric,
    highest first, so the model reads rankings off the table instead of working them out
    (it misranked an alphabetical list once). Returns (rows, note) for the prompt only."""
    if (query is None or query.order_by or (query.time and query.time.grain) or not query.dimensions
            or not query.metrics or query.metrics[0] not in result.columns):
        return result.rows, None
    i = result.columns.index(query.metrics[0])
    rows = sorted(result.rows, key=lambda r: (r[i] is None, -(float(r[i]) if r[i] is not None else 0)))
    return rows, f"(Rows sorted by {query.metrics[0]}, highest first.)"


def summarise_rows(result: QueryResult, percent: set[str] = frozenset()) -> str:
    """'Summary of all 480 rows: rep_name 20 distinct values; calls total 12,345, min 3, max 41'.
    Computed in code over EVERY row, so a long result is described whole, not from a cut-off."""
    parts = []
    for i, col in enumerate(result.columns):
        values = [r[i] for r in result.rows if r[i] is not None]
        numbers = [v for v in values if isinstance(v, (int, float, Decimal)) and not isinstance(v, bool)]
        if numbers and len(numbers) == len(values):
            pct = col in percent
            stats = [] if pct else [f"total {format_value(sum(numbers))}"]
            stats += [f"min {format_value(min(numbers), pct)}", f"max {format_value(max(numbers), pct)}"]
            parts.append(f"{col} {', '.join(stats)}")
        else:
            parts.append(f"{col} {len(set(map(str, values)))} distinct values")
    return f"Summary of all {len(result.rows)} rows: " + "; ".join(parts)


@dataclass
class Section:
    """One answered part: its question, the query that ran and the result table.
    period_weeks: weekly data points per period ('2026-01': 5), given when a monthly/quarterly
    trend is built from weekly data, so the model can flag uneven periods without guessing."""

    question: str
    query: SemanticQuery | None          # None: the SQL fallback answered (no SemanticQuery)
    result: QueryResult
    period_weeks: dict[str, int] | None = None
    assumptions: list[str] = field(default_factory=list)   # fallback: choices the SQL writer made
    role: str = "main"                   # "supporting": fetched by the analyst step, not asked by the user
    purpose: str | None = None           # supporting: what it adds, e.g. "shows mix, not just size"


FALLBACK_NOTE = ("Note: this question is outside the standard metrics, so the numbers come from SQL written "
                 "by the model rather than from the governed definitions. Check the assumptions above.")
SUPPORTING_FALLBACK_NOTE = ("Note: the main answer uses the standard metrics; some supporting context comes from "
                            "SQL written by the model rather than from the governed definitions.")


def empty_answer(description: str) -> str:
    return "No data matched this question.\n" + description


def _interpretation(s: Section, layer: SemanticLayer, data_range: str) -> str:
    if s.query is not None:
        return describe_query(s.query, layer, data_range)
    lines = ["Answered with SQL written by the model (outside the standard metrics)."]
    lines += [f"Assumption: {a}" for a in s.assumptions]
    return "\n".join(lines)


def _section_text(s: Section, layer: SemanticLayer, data_range: str) -> str:
    text = f"Interpretation:\n{_interpretation(s, layer, data_range)}\n\n"
    if not s.result.rows:
        return text + "Result: no data matched."
    text += f"Result table ({len(s.result.rows)} rows):\n{format_table(s.result, s.query, layer)}"
    if s.period_weeks:
        text += "\n\nWeekly data points per period: " + ", ".join(f"{p}: {n}" for p, n in s.period_weeks.items())
    return text


def write_answer(question: str, sections: list[Section], layer: SemanticLayer, data_range: str, model) -> str:
    """One main section = a normal question. Several = a decomposed question: one combined answer.
    Supporting sections (from the analyst step) are added after the main ones, clearly labelled.
    If any section came from the SQL fallback, a fixed note says so (added by code, not the model)."""
    mains = [s for s in sections if s.role == "main"]
    supports = [s for s in sections if s.role != "main" and s.result.rows]
    if any(s.query is None for s in mains):
        note = f"\n\n{FALLBACK_NOTE}"
    elif any(s.query is None for s in supports):
        note = f"\n\n{SUPPORTING_FALLBACK_NOTE}"
    else:
        note = ""
    if all(not s.result.rows for s in mains):
        return empty_answer("\n".join(_interpretation(s, layer, data_range) for s in mains)) + note
    if len(mains) == 1:
        body = _section_text(mains[0], layer, data_range)
    else:
        body = (f"The question was split into {len(mains)} parts. Answer each part briefly, then answer "
                f"the overall question from them (up to 200 words in total).\n\n" + "\n\n".join(
                    f"### Part {k}: {s.question}\n{_section_text(s, layer, data_range)}"
                    for k, s in enumerate(mains, 1)))
    for s in supports:
        body += (f"\n\n### Supporting analysis (fetched automatically, not asked by the user): "
                 f"{s.purpose or s.question}\nQuestion it answers: {s.question}\n{_section_text(s, layer, data_range)}")
    prompt = f"Question: {question}\n\nData coverage: {data_range}\n\n{body}"
    reply = model.invoke([SystemMessage(SYSTEM), HumanMessage(prompt)])
    return reply.text.strip() + note
