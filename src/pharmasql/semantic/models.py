"""Semantic layer schema.

Modeled loosely on dbt MetricFlow: physical tables get *dimensions* and
*measures*; *metrics* are the business concepts users ask about and are built
from measures (simple), other metrics (ratio / derived), plus optional filters.

The compiler only ever reads this object -- never raw column names -- which is
what lets the same compiler work on differently shaped client files.
"""

from __future__ import annotations

from typing import Literal

import networkx as nx
from pydantic import BaseModel, Field, model_validator

TimeGrain = Literal["day", "week", "month", "quarter", "year"]
FilterOp = Literal["=", "!=", "in", "not in", ">", ">=", "<", "<=", "between", "like"]


class Filter(BaseModel):
    """A predicate on a dimension. Shared by metric definitions and queries."""

    dimension: str
    op: FilterOp = "="
    value: str | int | float | bool | list[str | int | float | bool] | None = None


class Table(BaseModel):
    name: str
    description: str = ""
    kind: Literal["fact", "dimension"]
    primary_key: list[str] = Field(default_factory=list)
    grain: list[str] = Field(default_factory=list, description="Columns that make a row unique")
    time_column: str | None = Field(None, description="Fact tables: the column metric_time uses")
    time_grain: TimeGrain | None = Field(None, description="Finest grain of time_column")


class Join(BaseModel):
    left: str
    right: str
    on: list[tuple[str, str]] = Field(description="(left_column, right_column) pairs")
    relationship: Literal["many_to_one", "one_to_one"] = "many_to_one"


class Dimension(BaseModel):
    name: str
    table: str
    column: str | None = None
    expr: str | None = Field(None, description="SQL over the table's columns, used instead of column")
    type: Literal["categorical", "boolean", "numeric", "time"] = "categorical"
    description: str = ""
    synonyms: list[str] = Field(default_factory=list)
    sample_values: list[str | int | float | bool] = Field(default_factory=list)
    value_aliases: dict[str, list[str]] = Field(
        default_factory=dict,
        description="Approved spellings that mean the same thing in the DATA: canonical -> raw variants, "
                    "e.g. {Glucavex: [GLUCAVEX, 'Glucavex ', Glucavx]}. The data is never changed; "
                    "the compiler maps variants to the canonical value when filtering and grouping.")

    @model_validator(mode="after")
    def _column_or_expr(self) -> Dimension:
        if bool(self.column) == bool(self.expr):
            raise ValueError(f"dimension '{self.name}': set exactly one of column / expr")
        seen: dict[str, str] = {}
        for canonical, variants in self.value_aliases.items():
            for v in variants:
                if v in self.value_aliases:
                    raise ValueError(f"dimension '{self.name}': '{v}' is both a canonical value and a variant")
                if v in seen:
                    raise ValueError(f"dimension '{self.name}': variant '{v}' listed under both "
                                     f"'{seen[v]}' and '{canonical}'")
                seen[v] = canonical
        return self

    def alias_map(self) -> dict[str, str]:
        """raw variant -> canonical value."""
        return {v: canonical for canonical, variants in self.value_aliases.items() for v in variants}


class Measure(BaseModel):
    """A raw aggregation over one table. Not exposed to users directly."""

    name: str
    table: str
    agg: Literal["sum", "count", "count_distinct", "avg", "min", "max"]
    expr: str = Field(description="Column or SQL expression to aggregate; '*' allowed for count")
    additive: bool = Field(True, description="Safe to re-aggregate across dimensions?")


class Metric(BaseModel):
    name: str
    label: str = ""
    description: str = ""
    type: Literal["simple", "ratio", "derived"]
    synonyms: list[str] = Field(default_factory=list)
    format: Literal["number", "percent", "currency"] = "number"

    # simple
    measure: str | None = None
    filters: list[Filter] = Field(default_factory=list)
    # ratio
    numerator: str | None = None
    denominator: str | None = None
    # derived: expression over other metric names, e.g. "brand_nbrx - competitor_nbrx"
    expr: str | None = None
    metrics: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _shape(self) -> Metric:
        need = {"simple": [self.measure], "ratio": [self.numerator, self.denominator],
                "derived": [self.expr, self.metrics]}[self.type]
        if not all(need):
            raise ValueError(f"metric '{self.name}' of type {self.type} is missing required fields")
        return self


class SemanticLayer(BaseModel):
    version: int = 1
    name: str
    description: str = ""
    tables: list[Table]
    joins: list[Join] = Field(default_factory=list)
    dimensions: list[Dimension] = Field(default_factory=list)
    measures: list[Measure] = Field(default_factory=list)
    metrics: list[Metric] = Field(default_factory=list)

    # ---- lookups -------------------------------------------------------
    def table(self, name: str) -> Table:
        return _get(self.tables, name, "table")

    def dimension(self, name: str) -> Dimension:
        return _get(self.dimensions, name, "dimension")

    def measure(self, name: str) -> Measure:
        return _get(self.measures, name, "measure")

    def metric(self, name: str) -> Metric:
        return _get(self.metrics, name, "metric")

    def join_graph(self) -> nx.Graph:
        """Undirected graph of tables; the compiler finds join paths on it."""
        g = nx.Graph()
        g.add_nodes_from(t.name for t in self.tables)
        for j in self.joins:
            g.add_edge(j.left, j.right, join=j)
        return g

    def base_measures(self, metric_name: str) -> set[str]:
        """All measures a metric ultimately depends on (walks ratio/derived)."""
        m = self.metric(metric_name)
        if m.type == "simple":
            return {m.measure}
        children = [m.numerator, m.denominator] if m.type == "ratio" else m.metrics
        return set().union(*(self.base_measures(c) for c in children))

    # ---- internal consistency -----------------------------------------
    @model_validator(mode="after")
    def _references_resolve(self) -> SemanticLayer:
        errors: list[str] = []
        for kind, items in [("table", self.tables), ("dimension", self.dimensions),
                            ("measure", self.measures), ("metric", self.metrics)]:
            names = [i.name for i in items]
            dupes = {n for n in names if names.count(n) > 1}
            if dupes:
                errors.append(f"duplicate {kind} names: {sorted(dupes)}")

        tables = {t.name for t in self.tables}
        dims = {d.name for d in self.dimensions}
        measures = {m.name for m in self.measures}
        metrics = {m.name for m in self.metrics}

        for j in self.joins:
            for t in (j.left, j.right):
                if t not in tables:
                    errors.append(f"join references unknown table '{t}'")
        for d in self.dimensions:
            if d.table not in tables:
                errors.append(f"dimension '{d.name}' references unknown table '{d.table}'")
        for m in self.measures:
            if m.table not in tables:
                errors.append(f"measure '{m.name}' references unknown table '{m.table}'")
            elif self.table(m.table).kind != "fact":
                errors.append(f"measure '{m.name}' must live on a fact table")
        for m in self.metrics:
            refs = {"simple": [m.measure], "ratio": [m.numerator, m.denominator],
                    "derived": m.metrics}[m.type]
            pool = measures if m.type == "simple" else metrics
            errors += [f"metric '{m.name}' references unknown '{r}'" for r in refs if r not in pool]
            errors += [f"metric '{m.name}' filter uses unknown dimension '{f.dimension}'"
                       for f in m.filters if f.dimension not in dims]

        # ratio/derived metrics must not be cyclic
        g = nx.DiGraph()
        for m in self.metrics:
            for c in ([m.numerator, m.denominator] if m.type == "ratio" else m.metrics):
                if c:
                    g.add_edge(m.name, c)
        if not nx.is_directed_acyclic_graph(g):
            errors.append(f"metric dependency cycle: {nx.find_cycle(g)}")

        if errors:
            raise ValueError("invalid semantic layer:\n  - " + "\n  - ".join(errors))
        return self


def _get(items, name, kind):
    for i in items:
        if i.name == name:
            return i
    raise KeyError(f"unknown {kind} '{name}'")
