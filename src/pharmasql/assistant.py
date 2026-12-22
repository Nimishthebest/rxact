"""Ask a question, get an answer: the pipeline as a LangGraph graph.

                         ┌─ semantic / decompose ─► run ─┬─ triggers fired ─► analyst ─┬─ follow-ups ─► follow_up ─┐
                         │                               │                             └─ none ─────────────────────┤
                         │                               ├─ no triggers ───────────────────────────────────────────►├─► answer ─► END
START ► rewrite ► plan ──┼─ unsupported / failed ─► fallback ─┬─ ok ─────────────────────────────────────────────►┘
                         │                                    └─ no ─────────────────────────────────────────────► respond ─► END
                         └─ clarify / refuse ───────────────────────────────────────────────────────────────────► respond ─► END

  rewrite    follow-ups only: "What about Q1?" + the earlier turns -> one complete question
             (llm/rewrite.py). No earlier turns: no model call, the question is used as typed
  plan       LLM interprets the question; code compiles it and decides the route (llm/semantic_query.py)
  run        each part's compiled SQL through the read-only guardrail + DuckDB; then CODE checks
             whether the result needs more than one view (llm/analyst.py: analysis_triggers)
  analyst    only in analyst mode (ask(..., analyst=True)) and if a trigger fired: proposes up to 2 follow-up
             QUESTIONS (never SQL or numbers) with their purpose (llm/analyst.py)
  follow_up  each follow-up goes through the same planner -> compiler or SQL fallback -> guardrails
             as a user question; results are kept as "supporting" parts
  fallback   Sonnet writes SQL for what the semantic layer cannot express (llm/fallback.py)
  answer     LLM writes one answer: main parts first, supporting parts as clearly labelled context;
             per-week rates and "rose in N of N" checks are added by code, not the model
  respond    fixed text for every route that does not answer with numbers (no LLM: nothing invented)

Analyst mode is OFF by default. When code triggers fire with it off, the Answer carries a one-line
suggestion (Answer.suggestion) to ask again with it on: decided by code, no model involved.

Glass box: Answer.analysis records whether the analyst ran, which code triggers fired, which
follow-ups it asked and why; every supporting part keeps its own query and SQL (ask.py --show-sql).

The DuckDB connection is HARDENED when the Assistant is created (guardrails.py): no file, network,
ATTACH or COPY access, locked so SQL cannot undo it. Load data before creating the Assistant.

The Assistant keeps no chat itself: the caller passes the earlier turns to ask(history=...).
"""

from __future__ import annotations

import datetime as dt
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Literal, TypedDict

import duckdb
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel

from pharmasql.evals.compare import QueryResult, run_query
from pharmasql.guardrails import harden_connection
from pharmasql.llm.analyst import Analyst, AnalystDecision, FollowUp, analysis_triggers, suggestion_text
from pharmasql.llm.answer import Section, format_table, write_answer
from pharmasql.llm.fallback import FallbackResult, FallbackSQLWriter
from pharmasql.llm.rewrite import QuestionRewriter, Turn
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
    role: Literal["main", "supporting"] = "main"   # supporting: fetched by the analyst step
    purpose: str | None = None                      # supporting: what it adds
    query: SemanticQuery | None = None              # None when the fallback wrote the SQL
    assumptions: list[str] = []                     # fallback: choices the SQL writer made
    sql: str
    result: QueryResult
    shown: QueryResult | None = None                # result + per-week columns, when the answer was written from them


class Analysis(BaseModel):
    """What the analyst step did for this answer, so it is never a hidden step."""

    triggers: list[str] = []         # code reasons it was considered (empty: not a candidate)
    ran: bool = False                # the analyst model was asked (analyst mode was on)
    suggested: bool = False          # triggers fired with analyst mode off: the user was offered it
    reason: str | None = None        # the analyst's one-line reason
    follow_ups: list[str] = []       # follow-up questions it asked
    skipped: list[str] = []          # follow-ups that could not be answered, and why

    def describe(self) -> str:
        if not self.triggers:
            return "analyst: not needed (no triggers)"
        if not self.ran:
            state = "suggested" if self.suggested else "off"
            return f"analyst: {state} (triggers: {'; '.join(self.triggers)})"
        asked = "; ".join(self.follow_ups) or "none"
        skipped = f" skipped [{'; '.join(self.skipped)}]" if self.skipped else ""
        return f"analyst: triggers [{'; '.join(self.triggers)}] -> follow-ups [{asked}]{skipped} ({self.reason})"


class Answer(BaseModel):
    question: str                    # as the user typed it
    understood_as: str | None = None # follow-ups: the complete question that was answered
    route: AnswerRoute
    status: Status
    text: str
    parts: list[PartResult] = []
    analysis: Analysis = Analysis()
    suggestion: str | None = None    # offer of analyst mode (code-decided), shown after the answer
    errors: list[str] = []


class State(TypedDict, total=False):
    asked: str                       # what the user typed
    history: list[Turn]
    question: str                    # the complete question every later step works on
    understood_as: str | None
    rewrite_error: str | None
    analyst_on: bool
    plan: Plan
    fallback: FallbackResult
    parts: list[PartResult]
    triggers: list[str]
    decision: AnalystDecision
    supporting: list[PartResult]
    skipped: list[str]
    error: str
    answer: Answer


class Assistant:
    def __init__(self, con: duckdb.DuckDBPyConnection, layer: SemanticLayer, query_model, answer_model,
                 fallback_model=None, votes: int = 3, analyst_model=None, rewrite_model=None):
        """votes: independent plans per question; the majority route wins (llm/semantic_query.py).
        analyst_model: enables the analyst step for flagged questions; None turns it off.
        rewrite_model: enables follow-up questions (ask(history=...))."""
        self.con = harden_connection(con)
        self.layer = layer
        self.data_range = describe_data_range(con, layer)
        index = build_value_index(con, layer)
        self.distinct = {name: entry.distinct for name, entry in index.dimensions.items()}
        self.planner = VotingPlanner(SemanticQueryGenerator(layer, index, query_model, self.data_range), votes)
        self.answer_model = answer_model
        self.fallback = FallbackSQLWriter(con, layer, fallback_model, self.data_range) if fallback_model else None
        self.analyst = Analyst(analyst_model, layer) if analyst_model else None
        self.rewriter = QuestionRewriter(rewrite_model) if rewrite_model else None
        self.graph = self._build_graph()

    @classmethod
    def from_files(cls, data_files: list[Path], layer_path: Path, query_model, answer_model,
                   fallback_model=None, votes: int = 3, analyst_model=None, rewrite_model=None) -> Assistant:
        from pharmasql.ingest import connect, load_files

        con = connect()
        load_files(data_files, con)
        return cls(con, load_layer(layer_path), query_model, answer_model, fallback_model, votes, analyst_model,
                   rewrite_model)

    def ask(self, question: str, analyst: bool = False, history: list[Turn] | None = None) -> Answer:
        """analyst: run the analyst step for this question if code triggers fire. Off by default;
        when triggers fire with it off, the Answer carries a one-line suggestion to turn it on.
        history: earlier turns of this chat, oldest first, so follow-ups like "What about Q1?" work."""
        if history and self.rewriter is None:
            raise ValueError("follow-up questions need a rewrite_model")
        return self.graph.invoke({"asked": question, "history": history or [], "analyst_on": analyst})["answer"]

    # ---- the graph ------------------------------------------------------------------------------
    def _build_graph(self):
        g = StateGraph(State)
        for name, node in [("rewrite", self._rewrite), ("plan", self._plan), ("run", self._run), ("fallback", self._fallback),
                           ("analyst", self._analyst), ("follow_up", self._follow_up),
                           ("answer", self._answer), ("respond", self._respond)]:
            g.add_node(name, node)
        g.add_edge(START, "rewrite")
        g.add_edge("rewrite", "plan")
        g.add_conditional_edges("plan", self._after_plan, ["run", "fallback", "respond"])
        g.add_conditional_edges("run", self._after_run, ["analyst", "answer", "respond"])
        g.add_conditional_edges("analyst", lambda s: "follow_up" if s["decision"].follow_ups else "answer",
                                ["follow_up", "answer"])
        g.add_edge("follow_up", "answer")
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

    def _after_run(self, state: State) -> str:
        if state.get("error"):
            return "respond"
        wanted = state.get("triggers") and self.analyst is not None and state.get("analyst_on")
        return "analyst" if wanted else "answer"

    def _rewrite(self, state: State) -> State:
        if not state["history"]:
            return {"question": state["asked"]}
        r = self.rewriter.rewrite(state["asked"], state["history"])
        return {"question": r.question, "understood_as": r.understood_as, "rewrite_error": r.error}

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
        try:
            parts = self._run_plan(state["plan"])
        except Exception as e:  # noqa: BLE001 - report, don't crash the session
            return {"error": f"The query failed to run: {e}"}
        return {"parts": parts,
                "triggers": analysis_triggers(parts, state["plan"].route, self.layer, self.distinct)}

    def _run_plan(self, plan: Plan, role: str = "main", purpose: str | None = None) -> list[PartResult]:
        return [PartResult(question=p.question, query=p.query, sql=p.sql, role=role, purpose=purpose,
                           result=run_query(self.con.cursor(), p.sql)) for p in plan.parts]

    def _analyst(self, state: State) -> State:
        first = "\n\n".join(f"{p.question}\n{format_table(p.result, p.query, self.layer)}" for p in state["parts"])
        return {"decision": self.analyst.review(state["question"], first, state["triggers"])}

    def _follow_up(self, state: State) -> State:
        """Answer each follow-up exactly like a user question (planner -> compiler or fallback ->
        guardrails). A follow-up that cannot be answered is skipped and recorded, never guessed."""
        def answer_one(f: FollowUp) -> tuple[list[PartResult], str | None]:
            try:
                plan = self.planner.plan(f.question)
                if plan.route in ("semantic", "decompose"):
                    return self._run_plan(plan, "supporting", f.purpose), None
                if plan.route in ("unsupported", "failed") and self.fallback is not None:
                    res = self.fallback.answer(f.question)
                    if res.status == "answered":
                        return [PartResult(question=f.question, source="fallback", role="supporting",
                                           purpose=f.purpose, assumptions=res.assumptions, sql=res.sql,
                                           result=res.result)], None
                    return [], f"{f.question}: {res.reason}"
                return [], f"{f.question}: route {plan.route}"
            except Exception as e:  # noqa: BLE001 - a failed follow-up never breaks the main answer
                return [], f"{f.question}: {type(e).__name__}: {e}"

        follow_ups = state["decision"].follow_ups
        with ThreadPoolExecutor(max_workers=len(follow_ups)) as pool:
            done = list(pool.map(answer_one, follow_ups))
        return {"supporting": [p for parts, _ in done for p in parts],
                "skipped": [why for _, why in done if why]}

    def _answer(self, state: State) -> State:
        plan, parts = state["plan"], state["parts"] + state.get("supporting", [])
        sections = []
        for p in parts:
            weeks = self._weeks_by_period(p.query, p.result) if p.query else None
            p.shown = self.add_per_week(p.query, p.result, weeks)
            sections.append(Section(p.question, p.query, p.shown,
                                    self._week_labels(p.query, weeks) if weeks else None, p.assumptions,
                                    role=p.role, purpose=p.purpose))
        text = write_answer(state["question"], sections, self.layer, self.data_range, self.answer_model)
        route = "fallback" if state.get("fallback") else plan.route
        analysis = self._analysis_record(state)
        offer = (suggestion_text(analysis.triggers)
                 if analysis.triggers and self.analyst is not None and not state.get("analyst_on") else None)
        analysis.suggested = offer is not None
        return {"answer": Answer(question=state["asked"], understood_as=state.get("understood_as"), route=route,
                                 status="answered", text=text, parts=parts, analysis=analysis, suggestion=offer,
                                 errors=self._rewrite_errors(state) + plan.errors)}

    @staticmethod
    def _rewrite_errors(state: State) -> list[str]:
        return [state["rewrite_error"]] if state.get("rewrite_error") else []

    def _analysis_record(self, state: State) -> Analysis:
        decision = state.get("decision")
        return Analysis(triggers=state.get("triggers", []), ran=decision is not None,
                        reason=decision.reason if decision else None,
                        follow_ups=[f.question for f in decision.follow_ups] if decision else [],
                        skipped=state.get("skipped", []))

    def _respond(self, state: State) -> State:
        plan, fb = state["plan"], state.get("fallback")
        errors = self._rewrite_errors(state) + plan.errors + ([state["error"]] if state.get("error") else [])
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
        return {"answer": Answer(question=state["asked"], understood_as=state.get("understood_as"), route=route,
                                 status=status, text=text, errors=errors)}

    # ---- weeks per period: counted from the data, used for flags and per-week rates -------------
    def _weeks_by_period(self, query: SemanticQuery, result: QueryResult) -> dict[dt.date, int] | None:
        """For a month/quarter/year trend over WEEKLY data: weekly data points in each period shown.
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
        i = result.columns.index("metric_time")
        shown = sorted({(r[i].date() if isinstance(r[i], dt.datetime) else r[i]) for r in result.rows})
        return {p: counts.get(p, 0) for p in shown}

    def _week_labels(self, query: SemanticQuery, weeks: dict[dt.date, int]) -> dict[str, int]:
        grain = query.time.grain
        return {(f"{p.year}-Q{(p.month - 1) // 3 + 1}" if grain == "quarter" else
                 p.strftime("%Y-%m" if grain == "month" else "%Y")): n for p, n in weeks.items()}

    def weeks_per_period(self, query: SemanticQuery, result: QueryResult) -> dict[str, int] | None:
        weeks = self._weeks_by_period(query, result)
        return self._week_labels(query, weeks) if weeks else None

    def add_per_week(self, query: SemanticQuery | None, result: QueryResult,
                     weeks: dict[dt.date, int] | None) -> QueryResult:
        """When periods hold different numbers of weeks, add <metric>_per_week = total / weeks for
        additive metrics (sums and counts), so a trend is not read off uneven totals (H03).
        Plain arithmetic in code; the model only copies the result."""
        if query is None or not weeks or len(set(weeks.values())) < 2:
            return result
        additive = [m for m in query.metrics if m in result.columns and self.layer.metric(m).type == "simple"
                    and self.layer.measure(self.layer.metric(m).measure).agg in ("sum", "count")]
        if not additive:
            return result
        t, cols = result.columns.index("metric_time"), [result.columns.index(m) for m in additive]
        rows = []
        for r in result.rows:
            n = weeks.get(r[t].date() if isinstance(r[t], dt.datetime) else r[t]) or 0
            rows.append(tuple(r) + tuple((r[c] / n if n and r[c] is not None else None) for c in cols))
        return QueryResult(columns=result.columns + [f"{m}_per_week" for m in additive], rows=rows)

    def _first_simple_metric(self, name: str) -> str:
        """First simple metric under a (possibly ratio / derived) metric: it decides the fact table."""
        m = self.layer.metric(name)
        if m.type == "simple":
            return name
        return self._first_simple_metric(m.numerator if m.type == "ratio" else m.metrics[0])
