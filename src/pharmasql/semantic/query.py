"""SemanticQuery: the intermediate representation between the LLM and the compiler.

The LLM's only job on the governed path is to turn a free-text question into
one of these. Everything after that (metric resolution, joins, time logic,
SQL) is deterministic code.

Output column naming contract (so `order_by` can refer to them):
  - each requested dimension          -> <dimension name>
  - time grain, if set                -> metric_time
  - each metric                       -> <metric name>
  - with time.compare_to set, also    -> <metric>_previous, <metric>_change, <metric>_change_pct
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from .models import Filter, SemanticLayer, TimeGrain


class TimeSpec(BaseModel):
    """Exactly one way of picking the time window (or none = all time).

    Relative windows anchor on the latest date present in the data, not on
    today's date, so results are reproducible in evals.
    """

    grain: TimeGrain | None = Field(None, description="Group results by this time grain")
    start: date | None = None
    end: date | None = None
    last_n: int | None = Field(None, ge=1, description="e.g. last 4 weeks -> last_n=4, last_n_unit=week")
    last_n_unit: TimeGrain | None = None
    period_to_date: Literal["ytd", "qtd", "mtd"] | None = None
    compare_to: Literal["previous_period", "same_period_last_year"] | None = None

    @model_validator(mode="after")
    def _one_window(self) -> TimeSpec:
        modes = [self.start is not None or self.end is not None,
                 self.last_n is not None,
                 self.period_to_date is not None]
        if sum(modes) > 1:
            raise ValueError("use only one of start/end, last_n, period_to_date")
        if (self.last_n is None) != (self.last_n_unit is None):
            raise ValueError("last_n and last_n_unit go together")
        if self.compare_to and not any(modes):
            raise ValueError("compare_to needs a time window to compare against")
        return self


class OrderBy(BaseModel):
    field: str
    direction: Literal["asc", "desc"] = "desc"


class SemanticQuery(BaseModel):
    metrics: list[str] = Field(default_factory=list)
    dimensions: list[str] = Field(default_factory=list)
    filters: list[Filter] = Field(default_factory=list)
    time: TimeSpec | None = None
    order_by: list[OrderBy] = Field(default_factory=list)
    limit: int | None = Field(None, ge=1, le=10_000)

    # Escape hatch: the LLM says "this doesn't fit" and the router falls back to raw SQL
    cannot_express: bool = False
    reason: str | None = None

    @model_validator(mode="after")
    def _shape(self) -> SemanticQuery:
        if self.cannot_express:
            if not self.reason:
                raise ValueError("cannot_express requires a reason")
        elif not self.metrics:
            raise ValueError("at least one metric is required")
        return self

    def output_columns(self) -> list[str]:
        cols = list(self.dimensions)
        if self.time and self.time.grain:
            cols.append("metric_time")
        for m in self.metrics:
            cols.append(m)
            if self.time and self.time.compare_to:
                cols += [f"{m}_previous", f"{m}_change", f"{m}_change_pct"]
        return cols

    def validate_against(self, layer: SemanticLayer, check_values: bool = True) -> list[str]:
        """Return human-readable errors. Fed back to the LLM on retry, so be specific.

        check_values=False skips the check of filter values against the YAML's sample_values;
        used when a ValueIndex (built from the real data) checks them instead."""
        if self.cannot_express:
            return []
        errors: list[str] = []
        metric_names = {m.name for m in layer.metrics}
        dim_names = {d.name for d in layer.dimensions}

        for m in self.metrics:
            if m not in metric_names:
                errors.append(f"unknown metric '{m}'. Available: {sorted(metric_names)}")
        for d in self.dimensions:
            if d not in dim_names:
                errors.append(f"unknown dimension '{d}'. Available: {sorted(dim_names)}")
        for f in self.filters:
            if f.dimension not in dim_names:
                errors.append(f"filter on unknown dimension '{f.dimension}'")
                continue
            dim = layer.dimension(f.dimension)
            values = f.value if isinstance(f.value, list) else [f.value]
            if check_values and dim.type == "categorical" and dim.sample_values and f.op in ("=", "!=", "in", "not in"):
                known = {str(v).lower() for v in [*dim.sample_values, *dim.value_aliases, *dim.alias_map()]}
                bad = [v for v in values if str(v).lower() not in known]
                if bad and len(dim.sample_values) < 50:  # only enforce on closed, low-card sets
                    errors.append(f"value(s) {bad} not found for '{f.dimension}'. "
                                  f"Known values: {dim.sample_values}")
            if f.op in ("in", "not in", "between") and not isinstance(f.value, list):
                errors.append(f"filter op '{f.op}' on '{f.dimension}' needs a list value")

        valid_order = set(self.output_columns())
        for o in self.order_by:
            if o.field not in valid_order:
                errors.append(f"order_by '{o.field}' is not an output column. Use one of {sorted(valid_order)}")
        return errors
