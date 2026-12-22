"""Run a candidate SQL query safely and decide whether its result matches the gold result.

What goes in:   a DuckDB connection, a candidate SQL string, the gold SQL string
What comes out: a Comparison (status + reason + both results' shapes)
Who calls it:   the eval runner, for every system (naive baseline, System A, System B)

How "matches" is decided (execution accuracy, deliberately lenient about form, strict about numbers):
- Row ORDER is ignored. Top-N questions are still checked, because LIMIT changes WHICH rows exist.
- Column NAMES are ignored (gold says `trx`, a model may say `total_trx`).
- EXTRA columns are allowed (a model may add product_name next to the total), but every gold
  column must be found in the candidate, with the rows lining up.
- Values are normalised: floats rounded to 4 decimals, Decimals become floats, timestamps at
  midnight become dates, strings are stripped.
- A gold column that is a share or a percentage (its name ends in _share, _pct, _ratio or _rate) may
  also be answered as a percentage: 3.96 matches 0.0396. It needs at least one decimal, so a number
  that only happens to be close does not pass. Nothing else is rescaled.
"""

from __future__ import annotations

import datetime as dt
import threading
from collections import Counter
from decimal import Decimal
from typing import Literal

import duckdb
import sqlglot
from pydantic import BaseModel
from sqlglot import exp

MAX_ROWS = 100_000
FLOAT_DECIMALS = 4

Status = Literal["match", "mismatch", "error", "invalid", "no_sql", "not_scored"]


class QueryResult(BaseModel):
    columns: list[str]
    rows: list[tuple]


class Comparison(BaseModel):
    status: Status
    reason: str = ""
    gold_shape: tuple[int, int] | None = None   # (rows, columns)
    pred_shape: tuple[int, int] | None = None


# ---- safety -----------------------------------------------------------------------------------

def check_read_only(sql: str) -> str | None:
    """Return a reason if the SQL is not exactly one read-only query, else None."""
    try:
        statements = [s for s in sqlglot.parse(sql, read="duckdb") if s is not None]
    except sqlglot.errors.ParseError as e:
        return f"unparseable SQL: {str(e).splitlines()[0]}"
    if len(statements) != 1:
        return f"expected one statement, got {len(statements)}"
    if not isinstance(statements[0], exp.Query):
        return f"not a query: {type(statements[0]).__name__}"
    return None


def run_query(con: duckdb.DuckDBPyConnection, sql: str, timeout_s: float = 30.0) -> QueryResult:
    """Execute a read-only query with a time limit. Raises on invalid SQL, errors or timeout."""
    problem = check_read_only(sql)
    if problem:
        raise ValueError(problem)
    timer = threading.Timer(timeout_s, con.interrupt)  # stops runaway cross joins
    timer.start()
    try:
        cur = con.execute(sql)
        rows = cur.fetchmany(MAX_ROWS + 1)
        columns = [d[0] for d in cur.description]
    except duckdb.InterruptException as e:
        raise TimeoutError(f"query took longer than {timeout_s:.0f}s") from e
    finally:
        timer.cancel()
    if len(rows) > MAX_ROWS:
        raise ValueError(f"query returned more than {MAX_ROWS} rows")
    return QueryResult(columns=columns, rows=rows)


# ---- comparison -------------------------------------------------------------------------------

def normalise(value):
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, (float, Decimal)):
        f = round(float(value), FLOAT_DECIMALS)
        return int(f) if f.is_integer() else f   # 10.0 == 10, so SUM types don't matter
    if isinstance(value, dt.datetime):
        return value.date() if value.time() == dt.time(0) else value
    if isinstance(value, str):
        return value.strip()
    return value


PERCENT_NAMES = ("_share", "_pct", "_ratio", "_rate")


def _as_percent(gold: list, pred: list) -> list | None:
    """The gold fractions as percentages, rounded to as many decimals as `pred` uses (1 to 4). None: not percentages."""
    numbers = lambda values: all(v is None or (isinstance(v, (int, float, Decimal)) and not isinstance(v, bool)) for v in values)  # noqa: E731
    if not numbers(gold) or not numbers(pred):
        return None
    decimals = max((len(str(normalise(v)).partition(".")[2]) for v in pred if v is not None), default=0)
    if not decimals:
        return None
    return [None if v is None else normalise(round(float(v) * 100, decimals)) for v in gold]


def _sort_key(value):
    return (type(value).__name__, str(value))


def _column(rows: list[tuple], i: int) -> list:
    return sorted((r[i] for r in rows), key=_sort_key)


def compare_results(gold: QueryResult, pred: QueryResult) -> Comparison:
    """Does `pred` contain the gold answer? See the module docstring for the rules."""
    g_rows = [tuple(normalise(v) for v in r) for r in gold.rows]
    p_rows = [tuple(normalise(v) for v in r) for r in pred.rows]
    shapes = dict(gold_shape=(len(g_rows), len(gold.columns)), pred_shape=(len(p_rows), len(pred.columns)))

    if len(g_rows) != len(p_rows):
        return Comparison(status="mismatch", reason="different number of rows", **shapes)
    if len(pred.columns) < len(gold.columns):
        return Comparison(status="mismatch", reason="fewer columns than gold", **shapes)

    # 1. For each gold column, which candidate columns hold the same values (ignoring order)?
    p_cols = [_column(p_rows, j) for j in range(len(pred.columns))]
    candidates = []
    for i in range(len(gold.columns)):
        g_col = _column(g_rows, i)
        options = [(j, [r[i] for r in g_rows]) for j, p_col in enumerate(p_cols) if p_col == g_col]
        if gold.columns[i].lower().endswith(PERCENT_NAMES):
            for j, p_col in enumerate(p_cols):
                percent = _as_percent([r[i] for r in gold.rows], [r[j] for r in pred.rows])
                if percent is not None and sorted(percent, key=_sort_key) == p_col:
                    options.append((j, percent))
        if not options:
            return Comparison(status="mismatch", reason=f"no column matches gold column '{gold.columns[i]}'", **shapes)
        candidates.append(options)

    # 2. Pick one candidate column per gold column so that whole rows line up too.
    def search(i: int, chosen: list[tuple[int, list]]) -> bool:
        if i == len(candidates):
            return Counter(tuple(r[j] for j, _ in chosen) for r in p_rows) == Counter(zip(*(values for _, values in chosen)))
        return any(search(i + 1, chosen + [(j, values)]) for j, values in candidates[i] if j not in [c for c, _ in chosen])

    if search(0, []):
        return Comparison(status="match", **shapes)
    return Comparison(status="mismatch", reason="columns match individually but rows do not line up", **shapes)


def evaluate_sql(con: duckdb.DuckDBPyConnection, pred_sql: str | None, gold_sql: str | None,
                 timeout_s: float = 30.0) -> Comparison:
    """Run both queries and compare. Never raises: problems become a status."""
    if not gold_sql:
        return Comparison(status="not_scored", reason="no gold SQL for this item")
    if not pred_sql:
        return Comparison(status="no_sql", reason="system produced no SQL")
    if problem := check_read_only(pred_sql):
        return Comparison(status="invalid", reason=problem)
    gold = run_query(con, gold_sql, timeout_s)   # gold must work; tests/test_golden_set.py guards it
    try:
        pred = run_query(con, pred_sql, timeout_s)
    except Exception as e:  # noqa: BLE001 - any database error counts against the system
        return Comparison(status="error", reason=f"{type(e).__name__}: {str(e).splitlines()[0][:300]}")
    return compare_results(gold, pred)
