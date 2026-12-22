"""Load user files (Excel / CSV) into DuckDB, one table per sheet.

What goes in:   paths to .xlsx / .xls / .csv files
What comes out: tables in a DuckDB database + a LoadReport saying what was loaded
Who calls it:   the upload flow (uploads.py), tests, and the eval scripts

Rules:
- Data is loaded AS-IS. No values are changed or invented.
- Table and column names are normalised to snake_case so SQL stays simple
  ("Rx_Weekly" -> rx_weekly, "Week Ending Date" -> week_ending_date). The
  original names are kept in the report so the copilot can show users their
  own column names.
- Datetime columns whose values are all midnight become DATE, because pharma
  exports usually store plain dates and DATE makes time filters cleaner.
"""

from __future__ import annotations

import re
from pathlib import Path

import duckdb
import pandas as pd
from pydantic import BaseModel


class LoadedTable(BaseModel):
    table: str
    source_file: str
    source_sheet: str | None
    rows: int
    columns: dict[str, str]  # normalised name -> original name


class LoadReport(BaseModel):
    tables: list[LoadedTable]

    def table_names(self) -> list[str]:
        return [t.table for t in self.tables]


def to_snake(name: str) -> str:
    """'Week Ending Date' / 'WeekEndingDate' / 'week-ending.date' -> 'week_ending_date'."""
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", str(name).strip())
    s = re.sub(r"[^0-9a-zA-Z]+", "_", s).strip("_").lower()
    if not s:
        s = "col"
    if s[0].isdigit():
        s = f"t_{s}"
    return s


def connect(path: str | Path | None = None, read_only: bool = False) -> duckdb.DuckDBPyConnection:
    """Open a DuckDB database. None = in-memory (tests, quick runs)."""
    if path is None:
        return duckdb.connect(":memory:")
    return duckdb.connect(str(path), read_only=read_only)


def _dedupe(names: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    out = []
    for n in names:
        if n in seen:
            seen[n] += 1
            out.append(f"{n}_{seen[n]}")
        else:
            seen[n] = 0
            out.append(n)
    return out


def _clean_frame(df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, str]]:
    df = df.dropna(how="all").dropna(axis=1, how="all")  # empty rows/cols from Excel formatting
    original = [str(c) for c in df.columns]
    normalised = _dedupe([to_snake(c) for c in original])
    df.columns = normalised
    for col in df.columns:
        s = df[col]
        if s.dtype == object or pd.api.types.is_string_dtype(s):
            # CSVs store datetimes as text ("2024-07-03 09:15:00"); convert when EVERY value is ISO-like
            non_null = s.dropna().astype(str)
            if len(non_null) and non_null.str.match(r"^\d{4}-\d{2}-\d{2}").all():
                parsed = pd.to_datetime(s, errors="coerce", format="ISO8601")
                if parsed.notna().sum() == len(non_null):
                    df[col] = s = parsed
        if pd.api.types.is_datetime64_any_dtype(s):
            non_null = s.dropna()
            if len(non_null) and (non_null == non_null.dt.normalize()).all():
                df[col] = s.dt.date
    return df, dict(zip(normalised, original))


def load_files(paths: list[str | Path], con: duckdb.DuckDBPyConnection, taken: set[str] = frozenset()) -> LoadReport:
    """Load every sheet / CSV into its own table. Two sheets with one name (Sheet1 in two files) both stay:
    the second is named after its file too. taken: table names already used by earlier files."""
    loaded: list[LoadedTable] = []
    used = set(taken)
    for path in map(Path, paths):
        if path.suffix.lower() in (".xlsx", ".xls", ".xlsm"):
            frames = pd.read_excel(path, sheet_name=None)  # {sheet_name: DataFrame}
        elif path.suffix.lower() == ".csv":
            frames = {None: pd.read_csv(path)}
        else:
            raise ValueError(f"unsupported file type: {path.name}")

        for sheet, raw in frames.items():
            if raw.empty:
                continue
            df, colmap = _clean_frame(raw)
            table = to_snake(sheet if sheet is not None else path.stem)
            if table in used:
                table = base = f"{to_snake(path.stem)}_{table}"
                k = 2
                while table in used:
                    table, k = f"{base}_{k}", k + 1
            used.add(table)
            con.register("_incoming", df)
            con.execute(f'CREATE OR REPLACE TABLE "{table}" AS SELECT * FROM _incoming')
            con.unregister("_incoming")
            loaded.append(LoadedTable(
                table=table, source_file=path.name, source_sheet=sheet,
                rows=len(df), columns=colmap,
            ))
    return LoadReport(tables=loaded)
