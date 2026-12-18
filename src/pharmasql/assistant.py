"""Ask a question, get an answer: the pipeline as a LangGraph graph.

                         ┌─ semantic / decompose ─► run ──────┬─ ok ─────► answer ─► END
    START ─► plan ───────┼─ unsupported / failed ─► fallback ─┤
                         │                                     └─ no ─────► respond ─► END
                         └─ clarify / refuse ─────────────────────────────► respond ─► END

  plan      LLM interprets the question; code compiles it and decides the route (llm/semantic_query.py)
  run       each part's compiled SQL through the read-only guardrail + DuckDB
  fallback  Sonnet writes SQL for what the semantic layer cannot express (llm/fallback.py);
            only when a fallback model is given, otherwise those routes go to respond
  answer    LLM writes one answer from all parts' result tables (llm/answer.py); a fallback
            answer always carries a fixed note that the SQL was model-written
  respond   fixed text for every route that does not answer with numbers (no LLM: nothing invented)

The DuckDB connection is HARDENED when the Assistant is created (guardrails.py): no file, network,
ATTACH or COPY access, locked so SQL cannot undo it. Load data before creating the Assistant.

What goes in:   a question
What comes out: an Answer: the text, the route taken, and everything behind it (per part: question,
                SemanticQuery or fallback assumptions, SQL, result table)
Who calls it:   scripts/ask.py today; the API later

Not here yet (later parts): resuming the conversation after a clarifying question.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal, TypedDict

import duckdb
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel

from pharmasql.evals.compare import QueryResult, run_query
from pharmasql.guardrails import harden_connection
from pharmasql.llm.answer import Section, write_answer
from pharmasql.llm.fallback import FallbackResult, FallbackSQLWriter
from pharmasql.llm.semantic_query import Plan, SemanticQueryGenerator, VotingPlanner, describe_data_range
from pharmasql.semantic.loader import load_layer
from pharmasql.semantic.models import SemanticLayer
from pharmasql.semantic.query import SemanticQuery
from pharmasql.semantic.values import build_value_index

Status = Literal["answered", "clarify", "refuse", "unsupported", "failed"]
AnswerRoute = Literal["semantic", "decompose", "fallback", "clarify", "refuse", "unsupported", "failed"]


class PartResult(BaseModel):
    question: str
    source: Literal["semantic", "fallback"] = "semantic"
    query: SemanticQuery | None = None      # None when the fallback wrote the SQL
    assumptions: list[str] = []             # fallback: choices the SQL writer made
    sql: str
    result: QueryResult


class Answer(BaseModel):
    question: str
    route: AnswerRoute
    status: Status
    text: str
    parts: list[PartResult] = []
    errors: list[str] = []


class State(TypedDict, total=False):
    question: str
    plan: Plan
    fallback: FallbackResult
    parts: list[PartResult]
    error: str
    answer: Answer


class Assistant:
    def __init__(self, con: duckdb.DuckDBPyConnection, layer: SemanticLayer, query_model, answer_model,
                 fallback_model=None, votes: int = 3):
        """votes: independent plans per question; the majority route wins (llm/semantic_query.py)."""
        self.con = harden_connection(con)
        self.layer = layer
        self.data_range = describe_data_range(con, layer)
        self.planner = VotingPlanner(
            SemanticQueryGenerator(layer, build_value_index(con, layer), query_model, self.data_range), votes)
        self.answer_model = answer_model
        self.fallback = FallbackSQLWriter(con, layer, fallback_model, self.data_range) if fallback_model else None
        self.graph = self._build_graph()

    @classmethod
    def from_files(cls, data_files: list[Path], layer_path: Path, query_model, answer_model,
                   fallback_model=None, votes: int = 3) -> Assistant:
        from pharmasql.ingest import connect, load_files

        con = connect()
        load_files(data_files, con)
        return cls(con, load_layer(layer_path), query_model, answer_model, fallback_model, votes)

    def ask(self, question: str) -> Answer:
        return self.graph.invoke({"question": question})["answer"]

    # ---- the graph ------------------------------------------------------------------------------
    def _build_graph(self):
        g = StateGraph(State)
        g.add_node("plan", self._plan)
        g.add_node("run", self._run)
        g.add_node("fallback", self._fallback)
        g.add_node("answer", self._answer)
        g.add_node("respond", self._respond)
        g.add_edge(START, "plan")
        g.add_conditional_edges("plan", self._after_plan, ["run", "fallback", "respond"])
        g.add_conditional_edges("run", lambda s: "respond" if s.get("error") else "answer", ["answer", "respond"])
        g.add_conditional_edges("fallback", lambda s: "answer" if s.get("parts") else "respond", ["answer", "respond"])
        g.add_edge("answer", END)
        g.add_edge("respond", END)
        return g.compile()

    def _after_plan(self, state: State) -> str:
        route = state["plan"].route
        if route in ("semantic", "decompose"):
            return "run"
        if route in ("unsupported", "failed") and self.fallback is not None:
            return "fallback"
        return "respond"

    def _plan(self, state: State) -> State:
        return {"plan": self.planner.plan(state["question"])}

    def _fallback(self, state: State) -> State:
        res = self.fallback.answer(state["question"])
        if res.status != "answered":
            return {"fallback": res}
        part = PartResult(question=state["question"], source="fallback", assumptions=res.assumptions,
                          sql=res.sql, result=res.result)
        return {"fallback": res, "parts": [part]}

    def _run(self, state: State) -> State:
        parts = []
        for p in state["plan"].parts:
            try:
                parts.append(PartResult(question=p.question, query=p.query, sql=p.sql, result=run_query(self.con.cursor(), p.sql)))
            except Exception as e:  # noqa: BLE001 - report, don't crash the session
                return {"error": f"The query failed to run: {e}"}
        return {"parts": parts}

    def _answer(self, state: State) -> State:
        plan, parts = state["plan"], state["parts"]
        sections = [Section(p.question, p.query, p.result,
                            self.weeks_per_period(p.query, p.result) if p.query else None, p.assumptions)
                    for p in parts]
        text = write_answer(state["question"], sections, self.layer, self.data_range, self.answer_model)
        route = "fallback" if state.get("fallback") else plan.route
        return {"answer": Answer(question=state["question"], route=route, status="answered", text=text,
                                 parts=parts, errors=plan.errors)}

    def _respond(self, state: State) -> State:
        plan, fb = state["plan"], state.get("fallback")
        errors = plan.errors + ([state["error"]] if state.get("error") else [])
        if fb is not None:  # the fallback ran but did not answer
            errors += fb.errors
            if fb.status == "cannot_answer":
                route, status, text = "fallback", "refuse", f"The data cannot answer this: {fb.reason}"
            else:
                route, status, text = "fallback", "failed", f"I could not write a working query for this: {fb.reason}"
        elif state.get("error"):
            route, status, text = plan.route, "failed", state["error"]
        else:
            route, status = plan.route, plan.route
            text = plan.message or "I could not answer this question."
        return {"answer": Answer(question=state["question"], route=route, status=status, text=text, errors=errors)}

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
        rows = self.con.cursor().execute(  # a cursor per call: safe when questions run in parallel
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
