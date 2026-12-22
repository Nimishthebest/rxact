"""The analyst step, with scripted stand-in models (no API calls): code decides WHEN it runs,
follow-ups go through the normal planner/compiler, everything it did is recorded on the Answer,
and the code-side checks (per-week rates, change counts) are exact."""

import datetime as dt
from pathlib import Path

import pytest
import yaml
from langchain_core.messages import AIMessage

from pharmasql.assistant import Assistant
from pharmasql.evals import QueryResult
from pharmasql.llm import Interpretation
from pharmasql.llm.analyst import MAX_FOLLOW_UPS, Analyst, AnalystDecision, analysis_triggers, describe_catalogue
from pharmasql.llm.answer import change_check
from pharmasql.semantic import SemanticQuery, build_value_index, load_layer
from pharmasql.compiler import compile_query

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = yaml.safe_load((ROOT / "evals" / "golden" / "diabetes.yaml").read_text(encoding="utf-8"))["questions"]


class PlannerModel:
    """Plays back Interpretations (with the raw message the planner expects)."""

    def __init__(self, answers):
        self.answers, self.calls = list(answers), []

    def with_structured_output(self, schema, method, include_raw):
        return self

    def invoke(self, messages):
        self.calls.append(messages)
        a = self.answers.pop(0)
        return {"raw": AIMessage(content=str(a)), "parsed": Interpretation.model_validate(a), "parsing_error": None}


class AnalystModel:
    def __init__(self, decision: dict):
        self.decision, self.calls = decision, []

    def with_structured_output(self, schema, method):
        assert schema is AnalystDecision
        return self

    def invoke(self, messages):
        self.calls.append(messages)
        return AnalystDecision.model_validate(self.decision)


class TextModel:
    def __init__(self):
        self.calls = []

    def invoke(self, messages):
        self.calls.append(messages)
        return AIMessage(content="answer")


@pytest.fixture(scope="module")
def layer():
    return load_layer(ROOT / "semantic_layers" / "diabetes.yaml")


@pytest.fixture(scope="module")
def distinct(layer, diabetes):
    return {n: e.distinct for n, e in build_value_index(diabetes[0], layer).dimensions.items()}


class Part:
    def __init__(self, query, rows):
        self.query, self.result = query, QueryResult(columns=["x"], rows=[(1,)] * rows)


def sq(**kw):
    return SemanticQuery.model_validate(kw)


def one(query):
    return {"parts": [{"question": "main", "query": query}]}


def test_the_catalogue_offers_formulary_only_when_the_data_has_it(layer):
    assert "- formulary_status: Formulary tier" in describe_catalogue(layer)
    assert "- rx_weekly" not in describe_catalogue(layer)                 # its metrics are listed already
    without = layer.model_copy(update={"tables": [t for t in layer.tables if t.name != "formulary_status"]})
    model = AnalystModel({"reason": "fine"})
    prompt = Analyst(model, without).system.content[0]["text"].lower()
    assert "formulary" not in prompt and "also in the data" not in prompt


# ---- WHEN it runs: plain code -----------------------------------------------------------------

@pytest.mark.parametrize("query, rows, route, fires", [
    (dict(metrics=["trx"], dimensions=["territory_name"]), 20, "semantic", True),    # many groups, raw volume
    (dict(metrics=["trx"], dimensions=["region"]), 5, "semantic", False),            # few groups
    (dict(metrics=["market_share"], dimensions=["territory_name"]), 20, "semantic", False),  # already a share
    (dict(metrics=["trx"], dimensions=["territory_name"],
          time={"start": "2025-07-01", "end": "2025-12-31", "compare_to": "previous_period"}), 20, "semantic", False),
    (dict(metrics=["trx"]), 1, "decompose", True),                                   # several parts
    (dict(metrics=["trx"], time={"grain": "week"}), 104, "semantic", True),          # large result
])
def test_triggers(layer, distinct, query, rows, route, fires):
    assert bool(analysis_triggers([Part(sq(**query), rows)], route, layer, distinct)) is fires


def test_which_golden_questions_wake_the_analyst(layer, distinct, diabetes):
    """Simple questions should rarely trigger it (cost, speed); the measurement of the design."""
    con, _ = diabetes
    fired = set()
    for item in GOLDEN:
        if "semantic_query" not in item:
            continue
        q = SemanticQuery.model_validate(item["semantic_query"])
        result = con.execute(compile_query(q, layer)).fetchall()
        part = type("P", (), {"query": q, "result": QueryResult(columns=q.output_columns(), rows=result)})
        if analysis_triggers([part], item["expected_path"], layer, distinct):
            fired.add(item["id"])
    assert fired == {"S05", "S19", "H02", "H07", "H09"}  # 2 of 20 simple, 3 of 9 hard (as single queries)


# ---- the analyst model's output is bounded by code ------------------------------------------

def test_follow_ups_are_capped_and_prompt_shows_triggers(layer):
    many = {"follow_ups": [{"question": f"q{i}", "purpose": "p"} for i in range(5)], "reason": "r"}
    model = AnalystModel(many)
    decision = Analyst(model, layer).review("Q?", "table", ["ranking of many territory_name groups"])
    assert len(decision.follow_ups) == MAX_FOLLOW_UPS
    assert "ranking of many territory_name groups" in model.calls[0][1].content


# ---- the whole graph --------------------------------------------------------------------------

TERRITORIES = one({"metrics": ["trx"], "dimensions": ["territory_name"]})
MIX = one({"metrics": ["trx"], "dimensions": ["territory_name"],
           "filters": [{"dimension": "payer_channel", "value": "Commercial"}]})


def make(diabetes, layer, plans, decision=None):
    con, _ = diabetes
    analyst = AnalystModel(decision) if decision is not None else None
    a = Assistant(con, layer, PlannerModel(plans), TextModel(), votes=1, analyst_model=analyst)
    return a, analyst


def test_triggered_question_gets_supporting_parts(diabetes, layer):
    decision = {"follow_ups": [{"question": "Commercial TRx by territory", "purpose": "shows mix"}], "reason": "size"}
    a, analyst = make(diabetes, layer, [TERRITORIES, MIX], decision)
    ans = a.ask("Which territories have the most TRx?", analyst=True)
    assert ans.status == "answered" and len(analyst.calls) == 1
    assert [p.role for p in ans.parts] == ["main", "supporting"] and ans.parts[1].purpose == "shows mix"
    assert ans.analysis.ran and ans.analysis.follow_ups == ["Commercial TRx by territory"]
    assert "ranking of many territory_name groups" in ans.analysis.describe()
    prompt = a.answer_model.calls[0][1].content
    assert "Supporting analysis (fetched automatically, not asked by the user): shows mix" in prompt


def test_unanswerable_follow_up_is_skipped_and_recorded(diabetes, layer):
    decision = {"follow_ups": [{"question": "Adherence by territory", "purpose": "p"}], "reason": "r"}
    refuse = {"cannot_express": True, "category": "not_in_data", "reason": "no adherence"}
    a, _ = make(diabetes, layer, [TERRITORIES, refuse], decision)
    ans = a.ask("Which territories have the most TRx?", analyst=True)
    assert ans.status == "answered" and [p.role for p in ans.parts] == ["main"]
    assert ans.analysis.skipped == ["Adherence by territory: route refuse"]


def test_analyst_says_nothing_needed(diabetes, layer):
    a, analyst = make(diabetes, layer, [TERRITORIES], {"follow_ups": [], "reason": "already clear"})
    ans = a.ask("q", analyst=True)
    assert len(analyst.calls) == 1 and ans.analysis.ran and ans.analysis.follow_ups == []
    assert [p.role for p in ans.parts] == ["main"]


def test_simple_question_never_calls_the_analyst(diabetes, layer):
    a, analyst = make(diabetes, layer, [one({"metrics": ["trx"], "dimensions": ["region"]})], {"follow_ups": [], "reason": "r"})
    ans = a.ask("TRx by region?", analyst=True)
    assert analyst.calls == [] and not ans.analysis.triggers and ans.suggestion is None and "not needed" in ans.analysis.describe()


def test_no_analyst_model_means_no_offer(diabetes, layer):
    a, _ = make(diabetes, layer, [TERRITORIES])
    ans = a.ask("q", analyst=True)
    assert ans.analysis.triggers and not ans.analysis.ran and ans.suggestion is None
    assert "analyst: off" in ans.analysis.describe()


def test_mode_off_by_default_offers_it_without_calling_the_model(diabetes, layer):
    a, analyst = make(diabetes, layer, [TERRITORIES], {"follow_ups": [], "reason": "r"})
    ans = a.ask("Which territories have the most TRx?")
    assert analyst.calls == [] and not ans.analysis.ran and ans.analysis.suggested
    assert ans.suggestion.startswith("Analyst mode could add context here: the ranking covers many territories")
    assert "analyst: suggested" in ans.analysis.describe() and ans.suggestion not in ans.text


@pytest.mark.parametrize("triggers, phrase", [
    (["ranking of many rep_name groups (20) by raw volume (calls): x"], "the ranking covers many reps"),
    (["ranking of many hcp_id groups (300) by raw volume (trx): x"], "the ranking covers many hcp ids"),
    (["large result (480 rows): x", "the question has several parts"], "the result is large"),
])
def test_suggestion_text(triggers, phrase):
    from pharmasql.llm.analyst import suggestion_text
    text = suggestion_text(triggers)
    assert phrase in text and "up to 2 supporting views" in text
    assert suggestion_text([]) is None


# ---- code-side checks -------------------------------------------------------------------------

def test_per_week_rates_for_uneven_months(diabetes, layer):
    a, _ = make(diabetes, layer, [])
    query = sq(metrics=["trx"], time={"start": "2026-01-01", "end": "2026-02-28", "grain": "month"})
    result = QueryResult(columns=["metric_time", "trx"], rows=[(dt.date(2026, 1, 1), 500), (dt.date(2026, 2, 1), 400)])
    out = a.add_per_week(query, result, a._weeks_by_period(query, result))  # Jan has 5 weeks, Feb 4
    assert out.columns == ["metric_time", "trx", "trx_per_week"] and [r[2] for r in out.rows] == [100.0, 100.0]


def test_no_per_week_when_weeks_are_even(diabetes, layer):
    a, _ = make(diabetes, layer, [])
    query = sq(metrics=["trx"], time={"grain": "quarter"})
    result = QueryResult(columns=["metric_time", "trx"], rows=[(dt.date(2026, 1, 1), 1), (dt.date(2026, 4, 1), 1)])
    assert a.add_per_week(query, result, a._weeks_by_period(query, result)) is result  # 13 and 13


def test_change_check_counts_every_row():
    query = sq(metrics=["trx"], dimensions=["territory_name"],
               time={"start": "2025-07-01", "end": "2025-12-31", "compare_to": "previous_period"})
    rows = [("A", 10, 8, 2, 0.25), ("B", 5, 6, -1, -0.16), ("C", 4, 4, 0, 0.0)]
    result = QueryResult(columns=query.output_columns(), rows=rows)
    assert change_check(result, query) == "(Change check over all 3 rows: trx_change rose in 1, fell in 1, unchanged in 1.)"
    assert change_check(result, sq(metrics=["trx"], dimensions=["territory_name"])) is None


def test_fallback_in_supporting_part_only_gets_the_milder_note(layer):
    from pharmasql.llm.answer import FALLBACK_NOTE, SUPPORTING_FALLBACK_NOTE, Section, write_answer
    model = TextModel()
    main = Section("q", sq(metrics=["trx"]), QueryResult(columns=["trx"], rows=[(1,)]))
    support = Section("mix?", None, QueryResult(columns=["share"], rows=[(0.5,)]), role="supporting", purpose="mix")
    text = write_answer("q", [main, support], layer, "range", model)
    assert text.endswith(SUPPORTING_FALLBACK_NOTE) and FALLBACK_NOTE not in text


def test_skipped_follow_ups_are_shown_in_the_summary(diabetes, layer):
    decision = {"follow_ups": [{"question": "Adherence by territory", "purpose": "p"}], "reason": "r"}
    refuse = {"cannot_express": True, "category": "not_in_data", "reason": "no adherence"}
    a, _ = make(diabetes, layer, [TERRITORIES, refuse], decision)
    assert "skipped [Adherence by territory: route refuse]" in a.ask("q", analyst=True).analysis.describe()
