"""Load a semantic layer from YAML and check it against the real database.

What goes in:   a YAML file path (load_layer), then a DuckDB connection (validate_layer_against_db)
What comes out: a SemanticLayer object, and a list of problems found in the data ([] = all good)
Who calls it:   the app when a dataset's layer is saved or loaded; tests; later the copilot,
                which uses the error list to fix its own drafts

Two kinds of checking, on purpose:
- models.py checks the layer against ITSELF (references resolve, no cycles, ...).
  That happens inside load_layer(), because building a SemanticLayer runs those validators.
- this file checks the layer against the DATA: do the tables and columns exist, do the
  formulas actually run, are the declared joins really many-to-one, are sample values real?
A layer that passes both is safe for the compiler.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import yaml

from .models import SemanticLayer

TEMPORAL = ("DATE", "TIMESTAMP")


def load_layer(path: str | Path) -> SemanticLayer:
    """Read YAML and build a SemanticLayer. Raises ValueError listing every internal problem."""
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return SemanticLayer.model_validate(data)


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _columns(con: duckdb.DuckDBPyConnection, table: str) -> dict[str, str]:
    """column name -> data type, for one table ({} if the table doesn't exist)."""
    rows = con.execute("SELECT column_name, data_type FROM information_schema.columns "
                       "WHERE table_name = ?", [table]).fetchall()
    return dict(rows)


def _runs(con: duckdb.DuckDBPyConnection, sql: str) -> str | None:
    """Run a probe query; return the error message, or None if it worked."""
    try:
        con.execute(sql).fetchall()
        return None
    except duckdb.Error as e:
        return str(e).splitlines()[0]


def validate_layer_against_db(layer: SemanticLayer, con: duckdb.DuckDBPyConnection) -> list[str]:
    """Return a list of human-readable problems. Empty list = the layer matches the data."""
    errors: list[str] = []
    cols = {t.name: _columns(con, t.name) for t in layer.tables}

    # Tables, keys and time columns
    for t in layer.tables:
        if not cols[t.name]:
            errors.append(f"table '{t.name}' does not exist in the database")
            continue
        for c in [*t.primary_key, *t.grain]:
            if c not in cols[t.name]:
                errors.append(f"table '{t.name}': key/grain column '{c}' does not exist")
        if t.time_column:
            dtype = cols[t.name].get(t.time_column)
            if dtype is None:
                errors.append(f"table '{t.name}': time_column '{t.time_column}' does not exist")
            elif not dtype.startswith(TEMPORAL):
                errors.append(f"table '{t.name}': time_column '{t.time_column}' is {dtype}, not a date")
        if t.primary_key and cols[t.name]:
            key = ", ".join(_q(c) for c in t.primary_key)
            dupes = con.execute(f"SELECT COUNT(*) FROM (SELECT {key} FROM {_q(t.name)} "
                                f"GROUP BY {key} HAVING COUNT(*) > 1)").fetchone()[0]
            if dupes:
                errors.append(f"table '{t.name}': primary key {t.primary_key} is not unique ({dupes} duplicates)")

    # Joins: columns exist, and many_to_one really means the right side is unique
    for j in layer.joins:
        for lc, rc in j.on:
            if lc not in cols.get(j.left, {}):
                errors.append(f"join {j.left}->{j.right}: column '{lc}' not in '{j.left}'")
            if rc not in cols.get(j.right, {}):
                errors.append(f"join {j.left}->{j.right}: column '{rc}' not in '{j.right}'")
        if any("join " + f"{j.left}->{j.right}" in e for e in errors):
            continue
        rkey = ", ".join(_q(rc) for _, rc in j.on)
        dupes = con.execute(f"SELECT COUNT(*) FROM (SELECT {rkey} FROM {_q(j.right)} "
                            f"GROUP BY {rkey} HAVING COUNT(*) > 1)").fetchone()[0]
        if dupes:
            errors.append(f"join {j.left}->{j.right}: declared {j.relationship} but '{j.right}' has "
                          f"{dupes} duplicate keys, so the join would multiply rows")
        cond = " AND ".join(f"l.{_q(lc)} = r.{_q(rc)}" for lc, rc in j.on)
        unmatched = con.execute(f"SELECT COUNT(*) FROM {_q(j.left)} l LEFT JOIN {_q(j.right)} r "
                                f"ON {cond} WHERE r.{_q(j.on[0][1])} IS NULL").fetchone()[0]
        if unmatched:
            errors.append(f"join {j.left}->{j.right}: {unmatched} rows in '{j.left}' have no match "
                          f"(they would drop out of joined results)")

    # Dimensions: column exists or expression runs; sample values are real
    for d in layer.dimensions:
        if not cols.get(d.table):
            continue  # already reported as a missing table
        if d.column and d.column not in cols[d.table]:
            errors.append(f"dimension '{d.name}': column '{d.column}' not in '{d.table}'")
            continue
        expr = _q(d.column) if d.column else d.expr
        if (err := _runs(con, f"SELECT {expr} FROM {_q(d.table)} LIMIT 1")):
            errors.append(f"dimension '{d.name}': expression does not run: {err}")
            continue
        if (d.sample_values or d.value_aliases) and d.column:
            actual = {str(r[0]) for r in con.execute(
                f"SELECT DISTINCT {expr}::VARCHAR FROM {_q(d.table)} WHERE {expr} IS NOT NULL").fetchall()}
            missing = [v for v in d.sample_values if str(v) not in actual]
            if missing:
                errors.append(f"dimension '{d.name}': sample_values not found in data: {missing}")
            stale = [v for v in d.alias_map() if v not in actual]
            if stale:
                errors.append(f"dimension '{d.name}': value_aliases variants not found in data: {stale}")

    # Measures: the aggregation actually runs on its table
    agg_sql = {"sum": "SUM({})", "count": "COUNT({})", "count_distinct": "COUNT(DISTINCT {})",
               "avg": "AVG({})", "min": "MIN({})", "max": "MAX({})"}
    for m in layer.measures:
        if not cols.get(m.table):
            continue
        if (err := _runs(con, f"SELECT {agg_sql[m.agg].format(m.expr)} FROM {_q(m.table)}")):
            errors.append(f"measure '{m.name}': does not run on '{m.table}': {err}")

    # Facts must be able to reach every dimension table a metric filter needs
    graph = layer.join_graph()
    import networkx as nx
    for m in layer.metrics:
        if m.type != "simple":
            continue
        fact = layer.measure(m.measure).table
        for f in m.filters:
            target = layer.dimension(f.dimension).table
            if target != fact and not nx.has_path(graph, fact, target):
                errors.append(f"metric '{m.name}': filter on '{f.dimension}' needs table '{target}', "
                              f"which has no join path from '{fact}'")
    return errors
