"""Profile loaded tables: what each column looks like and how tables likely join.

What goes in:   a DuckDB connection with the user's tables loaded
What comes out: a DatasetProfile (Pydantic, JSON-serialisable)
Who calls it:   the semantic layer copilot (its main input), and the UI

Everything here is deterministic SQL + heuristics. The copilot LLM reads this
profile instead of raw data, which keeps prompts small and keeps patient-level
rows out of the LLM entirely.

Heuristics (deliberately simple and explainable; the copilot + user confirm them):
- role "time":      DATE / TIMESTAMP column
- role "id":        name looks like a key (_id, _key, _num, npi, id); _cd/_code only when the
                    column is unique or has > 20 values (state_cd is a dimension, terr_cd an id)
- role "measure":   numeric and not an id, and either the name looks like a quantity
                    (qty, trx, nrx, nbrx, cnt, count, amt, sales, units, volume) or it has
                    more than 20 distinct values; flags / deciles / indicators stay dimensions
- role "dimension": everything else
- join candidate:   column L in one table whose values are >= 95% contained in a UNIQUE
                    column R of another table. Names don't need to match (account_id ->
                    prscrbr_id is found by values), which is what messy client files need.
- wide format:      a table with 6+ columns named like months/quarters is flagged, since
                    it should be unpivoted to long format before querying
"""

from __future__ import annotations

import re
from itertools import permutations
from typing import Literal

import duckdb
from pydantic import BaseModel

TOP_N = 10           # sample values kept per low-cardinality column
LOW_CARD_MAX = 50    # columns with <= this many distinct values get sample values
CONTAINMENT_MIN = 0.95


class ColumnProfile(BaseModel):
    name: str
    dtype: str
    null_pct: float
    distinct: int
    is_unique: bool
    min: str | None = None
    max: str | None = None
    sample_values: list[str] = []
    role: Literal["id", "time", "measure", "dimension"]


class TableProfile(BaseModel):
    name: str
    rows: int
    columns: list[ColumnProfile]
    likely_kind: Literal["fact", "dimension"]
    notes: list[str] = []


class JoinCandidate(BaseModel):
    left: str          # many side
    left_column: str
    right: str         # one side (unique key)
    right_column: str
    containment: float  # share of left's distinct values found in right
    relationship: Literal["many_to_one", "one_to_one"]


class DatasetProfile(BaseModel):
    tables: list[TableProfile]
    joins: list[JoinCandidate]

    def table(self, name: str) -> TableProfile:
        return next(t for t in self.tables if t.name == name)


NUMERIC = ("TINYINT", "SMALLINT", "INTEGER", "BIGINT", "HUGEINT", "DOUBLE", "FLOAT", "DECIMAL", "REAL")
TEMPORAL = ("DATE", "TIMESTAMP")


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


ID_NAME = re.compile(r"(^id$|_id$|_key$|_num$|^npi)", re.I)
CODE_NAME = re.compile(r"(_cd$|_code$)", re.I)  # codes are ids only when high-cardinality or unique
QTY_NAME = re.compile(r"(qty|trx|nrx|nbrx|cnt|count|amt|amount|sales|units|volume)", re.I)
DIM_NAME = re.compile(r"(decile|_ind$|_flg$|flag|rank|_grp$|year|month|quarter)", re.I)
PERIOD_COL = re.compile(r"^(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)_?\d{2,4}$|^(q[1-4]|m\d{1,2}|w\d{1,2})_?\d{2,4}$|^\d{4}_?(q[1-4]|\d{2})$", re.I)


def _role(col: str, dtype: str, distinct: int, unique: bool) -> str:
    if dtype.startswith(TEMPORAL):
        return "time"
    if ID_NAME.search(col) or (CODE_NAME.search(col) and (unique or distinct > 20)):
        return "id"
    if dtype.startswith(NUMERIC) and not DIM_NAME.search(col):
        if QTY_NAME.search(col) or distinct > 20:
            return "measure"
    return "dimension"


def profile_table(con: duckdb.DuckDBPyConnection, table: str) -> TableProfile:
    rows = con.execute(f"SELECT COUNT(*) FROM {_q(table)}").fetchone()[0]
    cols = con.execute(
        "SELECT column_name, data_type FROM information_schema.columns "
        "WHERE table_name = ? ORDER BY ordinal_position", [table]).fetchall()

    profiles = []
    for col, dtype in cols:
        c = _q(col)
        nulls, distinct, mn, mx = con.execute(
            f"SELECT COUNT(*) - COUNT({c}), COUNT(DISTINCT {c}), MIN({c})::VARCHAR, MAX({c})::VARCHAR "
            f"FROM {_q(table)}").fetchone()
        unique = rows > 0 and distinct == rows and nulls == 0
        samples: list[str] = []
        if 0 < distinct <= LOW_CARD_MAX:
            samples = [r[0] for r in con.execute(
                f"SELECT {c}::VARCHAR FROM {_q(table)} WHERE {c} IS NOT NULL "
                f"GROUP BY {c} ORDER BY COUNT(*) DESC, {c} LIMIT {TOP_N}").fetchall()]
        profiles.append(ColumnProfile(
            name=col, dtype=dtype, null_pct=round(100 * nulls / rows, 2) if rows else 0.0,
            distinct=distinct, is_unique=unique, min=mn, max=mx, sample_values=samples,
            role=_role(col, dtype, distinct, unique),
        ))

    notes: list[str] = []
    period_cols = [p.name for p in profiles if PERIOD_COL.match(p.name)]
    if len(period_cols) >= 6:
        notes.append(f"wide format: {len(period_cols)} columns are named like periods "
                     f"({period_cols[0]} .. {period_cols[-1]}); unpivot to long format before querying")
        for p in profiles:
            if p.name in period_cols:
                p.role = "measure"
    has_measure = any(p.role == "measure" for p in profiles)
    has_time = any(p.role == "time" for p in profiles)
    n_ids = sum(p.role == "id" for p in profiles)
    # Facts: carry measures over time (Rx data), or are event logs (one row per call: time + several keys)
    kind = "fact" if (has_measure and has_time) or (has_time and n_ids >= 3 and rows > 1000) else "dimension"
    return TableProfile(name=table, rows=rows, columns=profiles, likely_kind=kind, notes=notes)


def _containment(con, left: str, lcol: str, right: str, rcol: str) -> float | None:
    try:
        found, total = con.execute(
            f"SELECT COUNT(*) FILTER (WHERE r.k IS NOT NULL), COUNT(*) FROM "
            f"(SELECT DISTINCT {_q(lcol)} AS k FROM {_q(left)} WHERE {_q(lcol)} IS NOT NULL) l "
            f"LEFT JOIN (SELECT {_q(rcol)} AS k FROM {_q(right)}) r ON l.k = r.k").fetchone()
    except duckdb.Error:  # incompatible types
        return None
    return found / total if total else None


def find_join_candidates(con: duckdb.DuckDBPyConnection, tables: list[TableProfile]) -> list[JoinCandidate]:
    """Value-based: L -> R when R is unique and nearly all of L's values exist in R."""
    out: list[JoinCandidate] = []
    # wide-format tables are skipped: they must be unpivoted before they can join meaningfully
    by_name = {t.name: {c.name: c for c in t.columns} for t in tables
               if not any(n.startswith("wide format") for n in t.notes)}
    for left, right in permutations(by_name, 2):
        for rname, rcol in by_name[right].items():
            if not rcol.is_unique or rcol.role in ("measure", "time"):
                continue
            for lname, lcol in by_name[left].items():
                if lcol.role in ("measure", "time"):
                    continue
                if lcol.dtype.startswith(NUMERIC) != rcol.dtype.startswith(NUMERIC):
                    continue
                # numeric keys like 1..N match almost anything; only accept them when names agree
                if lcol.dtype.startswith(NUMERIC) and lname != rname:
                    continue
                c = _containment(con, left, lname, right, rname)
                if c is None or c < CONTAINMENT_MIN:
                    continue
                rel = "one_to_one" if lcol.is_unique else "many_to_one"
                if rel == "one_to_one" and left > right:
                    continue  # report each one-to-one pair once
                out.append(JoinCandidate(left=left, left_column=lname, right=right, right_column=rname,
                                         containment=round(c, 4), relationship=rel))
    return out


def profile_dataset(con: duckdb.DuckDBPyConnection, tables: list[str] | None = None) -> DatasetProfile:
    if tables is None:
        tables = [r[0] for r in con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main' "
            "ORDER BY table_name").fetchall()]
    profiles = [profile_table(con, t) for t in tables]
    return DatasetProfile(tables=profiles, joins=find_join_candidates(con, profiles))
