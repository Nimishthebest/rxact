"""Compile a SemanticQuery into DuckDB SQL, using only the semantic layer.

What goes in:   a SemanticQuery (from the LLM or a test) and the dataset's SemanticLayer
What comes out: one read-only SQL string. Raises CompileError with specific, fixable messages
                (they are fed back to the LLM on retry).
Who calls it:   the governed answer path; tests; the eval runner

How the SQL is built (the same plan every time, so it can be trusted):

  1. Resolve metrics down to SIMPLE metrics (a measure + optional filter). market_share needs
     brand_trx and trx; trx_30d_eq needs days_supply.
  2. Group the simple metrics by the FACT table their measure lives on.
  3. For each fact table, write one aggregate CTE:
        SELECT <dimensions>, <metric_time>, <one aggregate per simple metric>
        FROM fact JOIN <only the dimension tables needed, found on the join graph>
        WHERE <query filters> AND <time window>
        GROUP BY <dimensions, metric_time>
     A metric's own filter becomes  SUM(x) FILTER (WHERE ...)  so it never leaks into the WHERE
     clause: market_share's numerator is filtered to our brand, its denominator is not.
  4. If several fact tables are involved (TRx and calls by region), join their CTEs on the
     shared dimensions. Aggregating each fact separately first is what stops double counting.
  5. The final SELECT computes ratio / derived metrics from the simple ones, then orders and
     limits. Output column names follow the contract in semantic/query.py.

Joins only follow declared joins, from the many side to the one side (fact -> dimension), so
rows are never multiplied. A dimension that cannot be reached from a metric's fact table is an
error, not a guess.
"""

from __future__ import annotations

import networkx as nx
import sqlglot
from sqlglot import exp

from pharmasql.semantic.issues import Issue, as_issue
from pharmasql.semantic.models import Dimension, Filter, Measure, Metric, SemanticLayer
from pharmasql.semantic.query import SemanticQuery
from pharmasql.semantic.values import ValueIndex, resolve_query_values

from .windows import Window, WindowError, resolve_windows

GRAIN_ORDER = ["day", "week", "month", "quarter", "year"]
PREV = "__prev"  # suffix for previous-period columns inside the CTEs


class CompileError(ValueError):
    """issues: typed problems (the router decides from their codes); errors: their messages."""

    def __init__(self, problems: list[str | Issue]):
        self.issues = [as_issue(p) for p in problems]
        self.errors = [i.message for i in self.issues]
        super().__init__("cannot compile query:\n  - " + "\n  - ".join(self.errors))


def compile_query(query: SemanticQuery, layer: SemanticLayer, pretty: bool = True,
                  values: ValueIndex | None = None) -> str:
    """values: the dataset's ValueIndex. When given, filter values are checked against (and
    respelled to match) the real data instead of the YAML's sample_values."""
    value_errors: list[Issue] = []
    if values is not None and not query.cannot_express:
        query, value_errors = resolve_query_values(query, values)
    return _Compiler(query, layer, check_values=values is None, value_errors=value_errors).compile(pretty)


# ---- SQL text helpers -------------------------------------------------------------------------

def q(name: str) -> str:
    """Quote an identifier."""
    return '"' + name.replace('"', '""') + '"'


def literal(value) -> str:
    """Safely render a value from the LLM as a SQL literal (escapes quotes)."""
    return exp.convert(value).sql(dialect="duckdb")


def qualify(expr: str, table: str) -> str:
    """'is_promoted_brand = ''Y''' on product_master -> "product_master"."is_promoted_brand" = 'Y'."""
    tree = sqlglot.parse_one(expr, read="duckdb")
    if isinstance(tree, exp.Column):  # plain column name
        return f"{q(table)}.{q(tree.name)}"
    for col in list(tree.find_all(exp.Column)):
        if not col.table:
            col.set("table", exp.to_identifier(table, quoted=True))
            col.set("this", exp.to_identifier(col.name, quoted=True))
    return tree.sql(dialect="duckdb")


def _wrap(sql: str) -> str:
    """Parenthesise an expression unless it is a single quoted column name."""
    return sql if sql.startswith('"') and sql.endswith('"') and sql.count('"') == 2 else f"({sql})"


def _between(col: str, window: Window) -> str:
    lo, hi = window
    if lo and hi:
        return f"{col} BETWEEN {lo} AND {hi}"
    return f"{col} >= {lo}" if lo else f"{col} <= {hi}"


# ---- the compiler -----------------------------------------------------------------------------

class _Compiler:
    def __init__(self, query: SemanticQuery, layer: SemanticLayer, check_values: bool = True,
                 value_errors: list[Issue] | None = None):
        self.query = query
        self.layer = layer
        self.check_values = check_values
        self.value_errors = value_errors or []
        self.time = query.time
        self.compare = bool(self.time and self.time.compare_to)
        self.grain = self.time.grain if self.time else None
        # Directed: many side -> one side. Walking it from a fact table never multiplies rows.
        self.graph = nx.DiGraph()
        self.graph.add_nodes_from(t.name for t in layer.tables)
        for j in layer.joins:
            self.graph.add_edge(j.left, j.right, join=j)

    # 1-2. what to compute, grouped by fact table -----------------------------------------------
    def simple_metrics(self, name: str) -> list[str]:
        m = self.layer.metric(name)
        if m.type == "simple":
            return [name]
        children = [m.numerator, m.denominator] if m.type == "ratio" else m.metrics
        return [s for c in children for s in self.simple_metrics(c)]

    def facts(self) -> dict[str, list[Metric]]:
        by_fact: dict[str, list[Metric]] = {}
        for name in self.query.metrics:
            for s in self.simple_metrics(name):
                metric = self.layer.metric(s)
                fact = self.layer.measure(metric.measure).table
                if metric not in by_fact.setdefault(fact, []):
                    by_fact[fact].append(metric)
        return by_fact

    def compile(self, pretty: bool) -> str:
        q_ = self.query
        if q_.cannot_express:
            raise CompileError([f"query marked cannot_express: {q_.reason}"])
        errors: list[str | Issue] = [*q_.validate_against(self.layer, check_values=self.check_values),
                                     *self.value_errors]
        if self.compare and self.grain:
            errors.append("compare_to cannot be combined with a time grain; "
                          "ask for the trend (grain) or the comparison (compare_to), not both")
        if errors:
            raise CompileError(errors)

        by_fact = self.facts()
        primary = next(iter(by_fact))
        try:
            current, previous = resolve_windows(self.time, self.anchor(primary))
        except WindowError as e:
            raise CompileError([str(e)]) from e

        ctes, errors = [], []
        for fact, metrics in by_fact.items():
            try:
                ctes.append((f"{fact}_agg", self.fact_cte(fact, metrics, current, previous)))
            except CompileError as e:
                errors += e.issues
        if errors:
            raise CompileError(errors)

        sql = "WITH " + ",\n".join(f"{q(name)} AS (\n{body}\n)" for name, body in ctes) + "\n" + self.final_select(ctes)
        tree = sqlglot.parse_one(sql, read="duckdb")  # catches any malformed SQL here, not at run time
        return tree.sql(dialect="duckdb", pretty=pretty)

    # 3. one aggregate CTE per fact table --------------------------------------------------------
    def anchor(self, fact: str) -> str:
        col = self.layer.table(fact).time_column
        return f"(SELECT CAST(MAX({q(col)}) AS DATE) FROM {q(fact)})" if col else "NULL"

    def fact_cte(self, fact: str, metrics: list[Metric], current: Window | None, previous: Window | None) -> str:
        table = self.layer.table(fact)
        errors: list[str | Issue] = []

        # tables to join: every dimension used by the query or by these metrics' own filters
        dims_used = list(self.query.dimensions) + [f.dimension for f in self.query.filters]
        dims_used += [f.dimension for m in metrics for f in m.filters]
        joins = self.join_clauses(fact, [self.layer.dimension(d) for d in dims_used], errors)

        select, group = [], []
        for d in self.query.dimensions:
            select.append(f"{self.dim_label_sql(self.layer.dimension(d))} AS {q(d)}")
        # Compared and grouped as a DATE: a TIMESTAMP column (e.g. call_datetime) would otherwise drop
        # everything after midnight on the last day of 'BETWEEN DATE .. AND DATE ..'. No-op on DATE columns.
        time_col = f"CAST({q(fact)}.{q(table.time_column)} AS DATE)" if table.time_column else None
        if (current or self.grain) and not time_col:
            errors.append(f"table '{fact}' has no time column, so its metrics cannot be filtered or grouped by time")
        if self.grain and time_col:
            finest = table.time_grain or "day"
            if GRAIN_ORDER.index(self.grain) < GRAIN_ORDER.index(finest):
                errors.append(f"'{fact}' data is {finest}ly, so it cannot be grouped by {self.grain}")
            elif self.grain == finest:
                select.append(f"{time_col} AS metric_time")
            else:
                select.append(f"CAST(DATE_TRUNC('{self.grain}', {time_col}) AS DATE) AS metric_time")
        group = list(range(1, len(select) + 1))
        if errors:
            raise CompileError(errors)

        cur_cond = _between(time_col, current) if current else None
        prev_cond = _between(time_col, previous) if previous else None
        for m in metrics:
            conds = [self.filter_sql(f) for f in m.filters]
            if self.compare:
                select.append(f"{self.agg_sql(m, conds + [cur_cond])} AS {q(m.name)}")
                select.append(f"{self.agg_sql(m, conds + [prev_cond])} AS {q(m.name + PREV)}")
            else:
                select.append(f"{self.agg_sql(m, conds)} AS {q(m.name)}")

        where = [self.filter_sql(f) for f in self.query.filters]
        if self.compare:
            where.append(f"({cur_cond} OR {prev_cond})")
        elif cur_cond:
            where.append(cur_cond)

        lines = ["SELECT " + ",\n       ".join(select), f"FROM {q(fact)}", *joins]
        if where:
            lines.append("WHERE " + "\n  AND ".join(where))
        if group:
            lines.append("GROUP BY " + ", ".join(map(str, group)))
        return "\n".join(lines)

    def join_clauses(self, fact: str, dims: list[Dimension], errors: list[str | Issue]) -> list[str]:
        edges: list[tuple[str, str]] = []
        for dim in dims:
            if dim.table == fact:
                continue
            try:
                paths = list(nx.all_shortest_paths(self.graph, fact, dim.table))
            except nx.NetworkXNoPath:
                errors.append(Issue(code="no_join_path", dimension=dim.name, table=fact, message=(
                    f"dimension '{dim.name}' (table {dim.table}) cannot be used with metrics "
                    f"from '{fact}': there is no join path between them")))
                continue
            if len(paths) > 1:
                errors.append(f"ambiguous join from '{fact}' to '{dim.table}': {paths}")
                continue
            for edge in zip(paths[0], paths[0][1:]):
                if edge not in edges:
                    edges.append(edge)
        clauses = []
        for left, right in edges:
            join = self.graph.edges[left, right]["join"]
            on = " AND ".join(f"{q(left)}.{q(lc)} = {q(right)}.{q(rc)}" for lc, rc in join.on)
            clauses.append(f"JOIN {q(right)} ON {on}")
        return clauses

    # column / filter / aggregate expressions -----------------------------------------------------
    def dim_sql(self, dim: Dimension) -> str:
        return qualify(dim.column or dim.expr, dim.table)

    def dim_label_sql(self, dim: Dimension) -> str:
        """The dimension as shown in results: approved spelling variants grouped under one label."""
        col = self.dim_sql(dim)
        if not dim.value_aliases:
            return col
        whens = " ".join(f"WHEN {literal(v)} THEN {literal(c)}" for v, c in dim.alias_map().items())
        return f"CASE {col} {whens} ELSE {col} END"

    def filter_sql(self, f: Filter) -> str:
        dim = self.layer.dimension(f.dimension)
        col = self.dim_sql(dim)
        if dim.type == "boolean":
            if f.op in ("=", "!=") and isinstance(f.value, bool):  # is_our_brand = true -> just the condition
                return col if (f.value == (f.op == "=")) else f"NOT ({col})"
            col = f"({col})"
        values = [self._canonical(dim, v) for v in (f.value if isinstance(f.value, list) else [f.value])]
        if f.value is None:
            return f"{col} IS {'NOT ' if f.op == '!=' else ''}NULL"
        if dim.value_aliases and f.op in ("=", "!=", "in", "not in"):
            # 'Glucavex' also matches its approved variants: IN ('Glucavex', 'GLUCAVEX', 'Glucavx')
            spellings = [s for v in values for s in [v, *dim.value_aliases.get(v, [])]]
            op = "IN" if f.op in ("=", "in") else "NOT IN"
            return f"{col} {op} ({', '.join(literal(s) for s in spellings)})"
        if dim.value_aliases:
            col = self.dim_label_sql(dim)  # other operators compare against the canonical label
        if f.op in ("in", "not in"):
            return f"{col} {f.op.upper()} ({', '.join(literal(v) for v in values)})"
        if f.op == "between":
            if len(values) != 2:
                raise CompileError([f"'between' on '{f.dimension}' needs exactly two values"])
            return f"{col} BETWEEN {literal(values[0])} AND {literal(values[1])}"
        if f.op == "like":
            return f"{col} ILIKE {literal(values[0])}"
        return f"{col} {f.op} {literal(values[0])}"

    @staticmethod
    def _canonical(dim: Dimension, value):
        """'glucavex' -> 'Glucavex' when the layer knows the value (the validator is case-insensitive);
        an approved variant ('Glucavx') -> its canonical value."""
        if isinstance(value, str):
            if value in dim.alias_map():
                return dim.alias_map()[value]
            for known in [*dim.value_aliases, *dim.sample_values]:
                if isinstance(known, str) and known.lower() == value.lower():
                    return known
        return value

    def agg_sql(self, metric: Metric, conds: list[str]) -> str:
        measure: Measure = self.layer.measure(metric.measure)
        expr = "*" if measure.expr == "*" else qualify(measure.expr, measure.table)
        body = {"sum": f"SUM({expr})", "count": f"COUNT({expr})", "count_distinct": f"COUNT(DISTINCT {expr})",
                "avg": f"AVG({expr})", "min": f"MIN({expr})", "max": f"MAX({expr})"}[measure.agg]
        conds = [c for c in conds if c]
        return f"{body} FILTER (WHERE {' AND '.join(conds)})" if conds else body

    # 4-5. combine CTEs, compute final metrics, order, limit --------------------------------------
    def metric_sql(self, name: str, suffix: str = "") -> str:
        m = self.layer.metric(name)
        if m.type == "simple":
            return q(name + suffix)
        if m.type == "ratio":
            return (f"{_wrap(self.metric_sql(m.numerator, suffix))} * 1.0 / "
                    f"NULLIF({self.metric_sql(m.denominator, suffix)}, 0)")
        tree = sqlglot.parse_one(m.expr, read="duckdb")
        for col in list(tree.find_all(exp.Column)):
            if col.name in m.metrics:
                col.replace(sqlglot.parse_one(_wrap(self.metric_sql(col.name, suffix)), read="duckdb"))
        return tree.sql(dialect="duckdb")

    def final_select(self, ctes: list[tuple[str, str]]) -> str:
        keys = list(self.query.dimensions) + (["metric_time"] if self.grain else [])
        select = [q(k) for k in keys]
        for name in self.query.metrics:
            cur = self.metric_sql(name)
            select.append(cur if cur == q(name) else f"{cur} AS {q(name)}")
            if self.compare:
                prev = self.metric_sql(name, PREV)
                select += [f"{prev} AS {q(name + '_previous')}",
                           f"{_wrap(cur)} - {_wrap(prev)} AS {q(name + '_change')}",
                           f"({_wrap(cur)} - {_wrap(prev)}) * 1.0 / NULLIF({prev}, 0) AS {q(name + '_change_pct')}"]

        source = q(ctes[0][0])
        for name, _ in ctes[1:]:
            if keys:
                source += f"\nFULL OUTER JOIN {q(name)} USING ({', '.join(q(k) for k in keys)})"
            else:
                source += f"\nCROSS JOIN {q(name)}"

        order = [f"{q(o.field)} {o.direction.upper()}" for o in self.query.order_by]
        ordered = {o.field for o in self.query.order_by}
        order += [q(k) for k in (["metric_time"] if self.grain else []) + list(self.query.dimensions)
                  if k not in ordered]  # tie-breakers: same question, same row order, every run

        lines = ["SELECT " + ",\n       ".join(select), f"FROM {source}"]
        if order:
            lines.append("ORDER BY " + ", ".join(order))
        if self.query.limit:
            lines.append(f"LIMIT {self.query.limit}")
        return "\n".join(lines)
