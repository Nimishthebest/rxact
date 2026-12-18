"""Compare two semantic layers on the same data: does a copilot draft mean the same as a reviewed layer?

What goes in:   a DuckDB connection with the dataset, a reference layer (hand-written, reviewed) and a
                candidate layer (e.g. a copilot draft)
What comes out: a LayerComparison: for each reference metric and dimension, the candidate's
                equivalents (if any), plus coverage numbers
Who calls it:   scripts/draft_layer.py --compare, and tests

Names are ignored on purpose (the draft may call `calls` `submitted_calls`); only meaning counts:
- metrics are equivalent when they give the same total over all the data. A draft whose calls
  metric also counts Planned calls gives a bigger total than the reference, so it does not match.
- dimensions are equivalent when they split the rows of the same table into the same groups, even
  with different labels ('In Person' vs 'In-Person'). Checked in SQL: the number of distinct
  (reference, candidate) pairs equals the number of distinct values on each side.
"""

from __future__ import annotations

import math

import duckdb
from pydantic import BaseModel

from pharmasql.compiler import compile_query
from pharmasql.semantic import SemanticLayer, SemanticQuery


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def metric_totals(con: duckdb.DuckDBPyConnection, layer: SemanticLayer) -> dict[str, float | None]:
    """Each metric over all the data (None if it does not run)."""
    out: dict[str, float | None] = {}
    for m in layer.metrics:
        try:
            value = con.execute(compile_query(SemanticQuery(metrics=[m.name]), layer, pretty=False)).fetchone()[0]
            out[m.name] = None if value is None else float(value)
        except Exception:  # noqa: BLE001
            out[m.name] = None
    return out


def _same_number(a: float | None, b: float | None) -> bool:
    return a is not None and b is not None and math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12)


def _same_grouping(con, table: str, ref_expr: str, cand_expr: str) -> bool:
    try:
        r, c, both = con.execute(
            f"SELECT COUNT(DISTINCT r), COUNT(DISTINCT c), COUNT(DISTINCT (r, c)) "
            f"FROM (SELECT ({ref_expr}) AS r, ({cand_expr}) AS c FROM {_q(table)} "
            f"WHERE ({ref_expr}) IS NOT NULL OR ({cand_expr}) IS NOT NULL)").fetchone()
    except duckdb.Error:
        return False
    return r == c == both and r > 0


class MetricMatch(BaseModel):
    reference: str
    total: float | None
    matches: list[str]


class DimensionMatch(BaseModel):
    reference: str
    table: str
    matches: list[str]


class LayerComparison(BaseModel):
    metrics: list[MetricMatch]
    dimensions: list[DimensionMatch]
    extra_metrics: list[str]          # candidate metrics with no reference equivalent
    extra_dimensions: list[str]

    @property
    def metric_coverage(self) -> float:
        return sum(bool(m.matches) for m in self.metrics) / len(self.metrics) if self.metrics else 1.0

    @property
    def dimension_coverage(self) -> float:
        return sum(bool(d.matches) for d in self.dimensions) / len(self.dimensions) if self.dimensions else 1.0

    def report(self, candidate_totals: dict[str, float | None] | None = None) -> str:
        lines = [f"Metrics covered: {sum(bool(m.matches) for m in self.metrics)}/{len(self.metrics)} "
                 f"({self.metric_coverage:.0%})"]
        for m in self.metrics:
            lines.append(f"  {'ok ' if m.matches else 'MISSING'} {m.reference} = {m.total}"
                         + (f"  ->  {', '.join(m.matches)}" if m.matches else ""))
        lines.append(f"Dimensions covered: {sum(bool(d.matches) for d in self.dimensions)}/{len(self.dimensions)} "
                     f"({self.dimension_coverage:.0%})")
        for d in self.dimensions:
            lines.append(f"  {'ok ' if d.matches else 'MISSING'} {d.reference} ({d.table})"
                         + (f"  ->  {', '.join(d.matches)}" if d.matches else ""))
        if self.extra_metrics:
            extra = [f"{n} = {candidate_totals.get(n)}" if candidate_totals else n for n in self.extra_metrics]
            lines.append("Draft metrics with no reference equivalent: " + "; ".join(extra))
        if self.extra_dimensions:
            lines.append("Draft dimensions with no reference equivalent: " + ", ".join(self.extra_dimensions))
        return "\n".join(lines)


def compare_layers(con: duckdb.DuckDBPyConnection, reference: SemanticLayer,
                   candidate: SemanticLayer) -> LayerComparison:
    ref_totals, cand_totals = metric_totals(con, reference), metric_totals(con, candidate)
    metrics = [MetricMatch(reference=name, total=total,
                           matches=[c for c, ct in cand_totals.items() if _same_number(total, ct)])
               for name, total in ref_totals.items()]

    def expr(d) -> str:
        return _q(d.column) if d.column else d.expr

    dimensions = [DimensionMatch(reference=rd.name, table=rd.table,
                                 matches=[cd.name for cd in candidate.dimensions
                                          if cd.table == rd.table and _same_grouping(con, rd.table, expr(rd), expr(cd))])
                  for rd in reference.dimensions]
    matched_m = {c for m in metrics for c in m.matches}
    matched_d = {c for d in dimensions for c in d.matches}
    return LayerComparison(
        metrics=metrics, dimensions=dimensions,
        extra_metrics=[m.name for m in candidate.metrics if m.name not in matched_m],
        extra_dimensions=[d.name for d in candidate.dimensions if d.name not in matched_d])
