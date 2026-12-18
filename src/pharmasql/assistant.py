"""Ask a question, get an answer: the pipeline as a LangGraph graph.

                         ┌─ semantic / decompose ─► run ─┬─ ok ─────► answer ─► END
    START ─► plan ───────┤                                └─ error ─► respond ─► END
                         └─ clarify / refuse / unsupported / failed ─► respond ─► END

  plan     LLM interprets the question; code compiles it and decides the route (llm/semantic_query.py)
  run      each part's SQL through the read-only guardrail + DuckDB
  answer   LLM writes one answer from all parts' result tables (llm/answer.py)
  respond  fixed text for every route that does not answer with numbers (no LLM: nothing invented)

What goes in:   a question
What comes out: an Answer: the text, the route taken, and everything behind it (per part: question,
                SemanticQuery, SQL, result table), so the user can see exactly how numbers were produced
Who calls it:   scripts/ask.py today; the API later

Not here yet (later parts): resuming the conversation after a clarifying question, and the SQL
fallback for the "unsupported" route.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal, TypedDict

import duckdb
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel

from pharmasql.evals.compare import QueryResult, run_query
from pharmasql.llm.answer import Section, write_answer
from pharmasql.llm.semantic_query import Plan, Route, SemanticQueryGenerator, describe_data_range
from pharmasql.semantic.loader import load_layer
from pharmasql.semantic.models import SemanticLayer
from pharmasql.semantic.query import SemanticQuery
from pharmasql.semantic.values import build_value_index

Status = Literal["answered", "clarify", "refuse", "unsupported", "failed"]


class PartResult(BaseModel):
    question: str
    query: SemanticQuery
    sql: str
    result: QueryResult


class Answer(BaseModel):
    question: str
    route: Route
    status: Status
    text: str
    parts: list[PartResult] = []
    errors: list[str] = []


class State(TypedDict, total=False):
    question: str
    plan: Plan
    parts: list[PartResult]
    error: str
    answer: Answer


class Assistant:
    def __init__(self, con: duckdb.DuckDBPyConnection, layer: SemanticLayer, query_model, answer_model):
        self.con = con
        self.layer = layer
        self.data_range = describe_data_range(con, layer)
        self.planner = SemanticQueryGenerator(layer, build_value_index(con, layer), query_model, self.data_range)
        self.answer_model = answer_model
        self.graph = self._build_graph()

    @classmethod
    def from_files(cls, data_files: list[Path], layer_path: Path, query_model, answer_model) -> Assistant:
        from pharmasql.ingest import connect, load_files

        con = connect()
        load_files(data_files, con)
        return cls(con, load_layer(layer_path), query_model, answer_model)

    def ask(self, question: str) -> Answer:
        return self.graph.invoke({"question": question})["answer"]

    # ---- the graph ------------------------------------------------------------------------------
    def _build_graph(self):
        g = StateGraph(State)
        g.add_node("plan", self._plan)
        g.add_node("run", self._run)
        g.add_node("answer", self._answer)
        g.add_node("respond", self._respond)
        g.add_edge(START, "plan")
        g.add_conditional_edges("plan", lambda s: "run" if s["plan"].route in ("semantic", "decompose") else "respond",
                                ["run", "respond"])
        g.add_conditional_edges("run", lambda s: "respond" if s.get("error") else "answer", ["answer", "respond"])
        g.add_edge("answer", END)
        g.add_edge("respond", END)
        return g.compile()

    def _plan(self, state: State) -> State:
        return {"plan": self.planner.plan(state["question"])}

    def _run(self, state: State) -> State:
        parts = []
        for p in state["plan"].parts:
            try:
                parts.append(PartResult(question=p.question, query=p.query, sql=p.sql, result=run_query(self.con, p.sql)))
            except Exception as e:  # noqa: BLE001 - report, don't crash the session
                return {"error": f"The query failed to run: {e}"}
        return {"parts": parts}

    def _answer(self, state: State) -> State:
        plan, parts = state["plan"], state["parts"]
        sections = [Section(p.question, p.query, p.result, self.weeks_per_period(p.query, p.result)) for p in parts]
        text = write_answer(state["question"], sections, self.layer, self.data_range, self.answer_model)
        return {"answer": Answer(question=state["question"], route=plan.route, status="answered", text=text,
                                 parts=parts, errors=plan.errors)}

    def _respond(self, state: State) -> State:
        plan = state["plan"]
        if state.get("error"):
            status, text = "failed", state["error"]
        else:
            status = "failed" if plan.route == "failed" else plan.route
            text = plan.message or "I could not answer this question."
        return {"answer": Answer(question=state["question"], route=plan.route, status=status, text=text,
                                 errors=plan.errors + ([state["error"]] if state.get("error") else []))}

    # ---- helpers --------------------------------------------------------------------------------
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
