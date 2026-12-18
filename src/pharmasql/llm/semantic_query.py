"""Question -> SemanticQuery with an LLM, then -> SQL with the compiler (the governed path).

What goes in:   a user question, the dataset's SemanticLayer and ValueIndex, a chat model
What comes out: a Generation: the SemanticQuery, the compiled SQL (or None if the model said the
                question cannot be expressed), how many attempts it took, and any errors
Who calls it:   the eval runner today (system "semantic"); the LangGraph pipeline later

The LLM never writes SQL here. It only fills in a SemanticQuery: which metrics, dimensions,
filters and time window, using names from the semantic layer. Then:
  1. compile_query() checks every name and value against the layer and the real data.
  2. If anything is wrong, the compiler's errors ("value 'Glucavx' does not exist ... Did you
     mean: Glucavex?") go back to the model ONCE, and it returns a corrected query.
  3. If it is still wrong, we give up and raise; the router will send it to the SQL fallback.

The system prompt (instructions + the layer catalogue + the value lists) is identical for every
question of a dataset, so it is marked for prompt caching: after the first question it costs
about a tenth of the normal input price.
"""

from __future__ import annotations

from collections.abc import Sequence

import duckdb
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from pydantic import BaseModel

from pharmasql.compiler import CompileError, compile_query
from pharmasql.semantic.models import SemanticLayer
from pharmasql.semantic.query import SemanticQuery
from pharmasql.semantic.values import ValueIndex

INSTRUCTIONS = """\
You translate business questions about pharma commercial data into a SemanticQuery (JSON).
You never write SQL. You choose metric, dimension and filter names ONLY from the catalogue below.

How to fill the SemanticQuery
- metrics: the numbers asked for, by metric name. Use synonyms to map the user's wording.
- dimensions: what to break the numbers down by ("by region", "for each product", "top HCPs").
- filters: restrictions ("for Glucavex", "Commercial plans only"), using exact values from the
  value lists. Fix obvious spelling mistakes in the question to the closest listed value.
- time:
  - Calendar periods use start/end dates: Q2 2026 = 2026-04-01..2026-06-30, "2025" = 2025-01-01..2025-12-31,
    "first half of 2026" = 2026-01-01..2026-06-30.
  - "last N weeks/months" -> last_n + last_n_unit (anchored on the latest date in the data, not today).
  - "year to date", "quarter to date" -> period_to_date.
  - A trend or "monthly/weekly ..." -> grain. A trend over a year with no grain stated -> grain: month.
  - "compared with the previous quarter", "vs last year" -> compare_to (needs a window; never with grain).
  - No period mentioned -> leave time empty (all data).
- order_by / limit: for "top N", "highest", "ranked" questions. order_by fields must be output columns
  (requested dimension names, metric names, or metric_time).
- Ratio metrics such as market_share already compare our brand with the whole market: do NOT also
  filter product_name, or the denominator becomes our brand only.

When the question does not fit, set cannot_express = true and explain why in reason. For example:
set logic ("wrote X but not Y"), formulary status or tiers (not modelled yet), data that does not
exist (patients, adherence, prices), or a value that is not in the value lists.

Data covers {data_range}.

## Metrics
{metrics}

## Dimensions
{dimensions}

## Values that exist in the data
{values}
"""


class Generation(BaseModel):
    question: str
    query: SemanticQuery | None = None
    sql: str | None = None
    attempts: int = 0
    errors: list[str] = []   # errors from every attempt, for debugging and evals

    @property
    def cannot_express(self) -> bool:
        return bool(self.query and self.query.cannot_express)


class GenerationFailed(RuntimeError):
    def __init__(self, generation: Generation):
        self.generation = generation
        super().__init__(f"no valid SemanticQuery after {generation.attempts} attempts: {generation.errors[-1]}")


# ---- prompt -----------------------------------------------------------------------------------

def describe_data_range(con: duckdb.DuckDBPyConnection, layer: SemanticLayer) -> str:
    parts = []
    for t in layer.tables:
        if t.kind == "fact" and t.time_column:
            lo, hi = con.execute(f'SELECT MIN("{t.time_column}"), MAX("{t.time_column}") FROM "{t.name}"').fetchone()
            parts.append(f"{t.name} {lo} to {hi} ({t.time_grain or 'day'}ly)")
    return "; ".join(parts) or "an unknown period"


def build_system_prompt(layer: SemanticLayer, index: ValueIndex, data_range: str) -> str:
    def synonyms(items: Sequence[str]) -> str:
        return f" Synonyms: {', '.join(items)}." if items else ""

    metrics = "\n".join(
        f"- {m.name} ({m.label or m.name}, {m.type}): {' '.join(m.description.split())}{synonyms(m.synonyms)}"
        for m in layer.metrics)
    dimensions = "\n".join(
        f"- {d.name} [{d.type}, from {d.table}]: {' '.join(d.description.split())}{synonyms(d.synonyms)}"
        for d in layer.dimensions)
    return INSTRUCTIONS.format(data_range=data_range, metrics=metrics, dimensions=dimensions,
                               values=index.describe_for_prompt())


# ---- generation -------------------------------------------------------------------------------

class SemanticQueryGenerator:
    def __init__(self, layer: SemanticLayer, index: ValueIndex, model, data_range: str, max_attempts: int = 2):
        self.layer = layer
        self.index = index
        self.max_attempts = max_attempts
        # Native structured output (JSON schema), not a forced tool call: works on every current model.
        self.model = model.with_structured_output(SemanticQuery, method="json_schema", include_raw=True)
        self.system = SystemMessage(content=[{
            "type": "text", "text": build_system_prompt(layer, index, data_range),
            "cache_control": {"type": "ephemeral"},
        }])

    def generate(self, question: str) -> Generation:
        gen = Generation(question=question)
        messages: list[BaseMessage] = [self.system, HumanMessage(question)]
        while gen.attempts < self.max_attempts:
            gen.attempts += 1
            out = self.model.invoke(messages)
            raw: AIMessage = out["raw"]
            query: SemanticQuery | None = out["parsed"]
            if query is None:  # JSON did not satisfy SemanticQuery's own rules
                problems = [f"the query is invalid: {out['parsing_error']}"]
            elif query.cannot_express:
                gen.query = query
                return gen
            else:
                try:
                    gen.query, gen.sql = query, compile_query(query, self.layer, values=self.index)
                    return gen
                except CompileError as e:
                    gen.query, problems = query, e.errors
            gen.errors += problems
            messages += [raw, HumanMessage(
                "That SemanticQuery was rejected:\n- " + "\n- ".join(problems) +
                "\nReturn a corrected SemanticQuery (or cannot_express if it truly does not fit).")]
        raise GenerationFailed(gen)
