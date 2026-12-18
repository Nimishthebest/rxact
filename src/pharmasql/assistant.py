"""Ask a question, get an answer: the governed path end to end.

    question -> SemanticQuery (LLM) -> SQL (compiler) -> guardrail + DuckDB -> answer (LLM)

What goes in:   a question
What comes out: an Answer: the answer text plus everything behind it (query, SQL, result table),
                so the user can see exactly how the number was produced
Who calls it:   scripts/ask.py today; the LangGraph pipeline / API later

Not here yet (later parts): the router (clarify / decompose / refuse) and the SQL fallback.
Until then, questions the semantic layer cannot express get a clear "not supported yet" status.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import duckdb
from pydantic import BaseModel

from pharmasql.evals.compare import QueryResult, run_query
from pharmasql.llm.answer import write_answer
from pharmasql.llm.semantic_query import GenerationFailed, SemanticQueryGenerator, describe_data_range
from pharmasql.semantic.loader import load_layer
from pharmasql.semantic.models import SemanticLayer
from pharmasql.semantic.query import SemanticQuery
from pharmasql.semantic.values import build_value_index

Status = Literal["answered", "cannot_express", "failed"]


class Answer(BaseModel):
    question: str
    status: Status
    text: str
    query: SemanticQuery | None = None
    sql: str | None = None
    result: QueryResult | None = None
    errors: list[str] = []


class Assistant:
    def __init__(self, con: duckdb.DuckDBPyConnection, layer: SemanticLayer, query_model, answer_model):
        self.con = con
        self.layer = layer
        self.data_range = describe_data_range(con, layer)
        self.generator = SemanticQueryGenerator(layer, build_value_index(con, layer), query_model, self.data_range)
        self.answer_model = answer_model

    @classmethod
    def from_files(cls, data_files: list[Path], layer_path: Path, query_model, answer_model) -> Assistant:
        from pharmasql.ingest import connect, load_files

        con = connect()
        load_files(data_files, con)
        return cls(con, load_layer(layer_path), query_model, answer_model)

    def ask(self, question: str) -> Answer:
        try:
            gen = self.generator.generate(question)
        except GenerationFailed as e:
            return Answer(question=question, status="failed", query=e.generation.query, errors=e.generation.errors,
                          text="I could not turn this question into a valid query: " + e.generation.errors[-1])
        if gen.cannot_express:
            return Answer(question=question, status="cannot_express", query=gen.query,
                          text=f"This question is outside what the semantic layer can answer yet: {gen.query.reason}")
        try:
            result = run_query(self.con, gen.sql)
        except Exception as e:  # noqa: BLE001 - report, don't crash the session
            return Answer(question=question, status="failed", query=gen.query, sql=gen.sql,
                          errors=[str(e)], text=f"The query failed to run: {e}")
        text = write_answer(question, gen.query, result, self.layer, self.data_range, self.answer_model,
                            period_weeks=self.weeks_per_period(gen.query, result))
        return Answer(question=question, status="answered", text=text, query=gen.query, sql=gen.sql, result=result)

    def weeks_per_period(self, query: SemanticQuery, result: QueryResult) -> dict[str, int] | None:
        """For a month/quarter/year trend over WEEKLY data: how many weeks fall in each period shown.
        Counted from the data itself (distinct week dates), not from a calendar rule."""
        grain = query.time.grain if query.time else None
        if grain not in ("month", "quarter", "year") or "metric_time" not in result.columns:
            return None
        fact = self.layer.table(self.layer.measure(self.layer.metric(
            self._first_simple_metric(query.metrics[0])).measure).table)
        if fact.time_grain != "week" or not fact.time_column:
            return None
        rows = self.con.execute(
            f"SELECT CAST(DATE_TRUNC('{grain}', \"{fact.time_column}\") AS DATE), COUNT(DISTINCT \"{fact.time_column}\") "
            f'FROM "{fact.name}" GROUP BY 1').fetchall()
        counts = dict(rows)
        shown = sorted({r[result.columns.index("metric_time")] for r in result.rows})
        label = {"month": "%Y-%m", "quarter": None, "year": "%Y"}[grain]
        out = {}
        for period in shown:
            key = period.date() if hasattr(period, "date") else period
            name = f"{key.year}-Q{(key.month - 1) // 3 + 1}" if label is None else key.strftime(label)
            out[name] = counts.get(key, 0)
        return out

    def _first_simple_metric(self, name: str) -> str:
        """First simple metric under a (possibly ratio / derived) metric: it decides the fact table."""
        m = self.layer.metric(name)
        if m.type == "simple":
            return name
        return self._first_simple_metric(m.numerator if m.type == "ratio" else m.metrics[0])
