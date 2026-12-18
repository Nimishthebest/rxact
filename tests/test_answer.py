"""The answer step and the LangGraph pipeline, with scripted stand-in models (no API calls):
numbers are formatted before the model sees them, empty results never reach the model, week counts
come from the data, decomposed questions get one combined answer, and every route ends in an Answer."""

import datetime as dt
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

from pharmasql.assistant import Assistant
from pharmasql.evals import QueryResult
from pharmasql.llm import Interpretation
from pharmasql.llm.answer import Section, describe_query, format_table, format_value, write_answer
from pharmasql.semantic import SemanticQuery, load_layer

ROOT = Path(__file__).resolve().parents[1]
RANGE = "rx_weekly 2024-07-05 to 2026-06-26 (weekly)"


class Scripted:
    """Stand-in chat model: plays back answers, records what it was sent. Dict answers are parsed
    into whichever schema the caller asked for (Interpretation for the planner, FallbackSQL...)."""

    def __init__(self, answers):
        self.answers, self.calls, self.schema = list(answers), [], Interpretation

    def with_structured_output(self, schema, method, include_raw):
        self.schema = schema
        return self

    def invoke(self, messages):
        self.calls.append(messages)
        answer = self.answers.pop(0)
        if isinstance(answer, dict):
            return {"raw": AIMessage(content=str(answer)), "parsed": self.schema.model_validate(answer),
                    "parsing_error": None}
        return AIMessage(content=answer)


@pytest.fixture(scope="module")
def layer():
    return load_layer(ROOT / "semantic_layers" / "diabetes.yaml")


def sq(**kw):
    return SemanticQuery.model_validate(kw)


def one(query: dict) -> dict:
    return {"parts": [{"question": "q", "query": query}]}


# ---- formatting -------------------------------------------------------------------------------

@pytest.mark.parametrize("value, percent, text", [
    (0.34512, True, "34.5%"), (12345, False, "12,345"), (12345.0, False, "12,345"), (1234.56, False, "1,234.6"),
    (None, False, "-"), (dt.datetime(2026, 1, 1), False, "2026-01-01"), ("West", False, "West"),
])
def test_format_value(value, percent, text):
    assert format_value(value, percent) == text


def test_table_formats_percent_metrics_and_change(layer):
    query = sq(metrics=["market_share"], time={"start": "2026-04-01", "end": "2026-06-30", "compare_to": "previous_period"})
    result = QueryResult(columns=query.output_columns(), rows=[(0.2, 0.18, 0.02, 0.1111)])
    table = format_table(result, query, layer)
    assert "market_share (TRx market share)" in table
    assert "20.0% | 18.0% | 2.0% | 11.1%" in table


def test_long_tables_come_with_a_summary_of_every_row(layer):
    query = sq(metrics=["trx"], dimensions=["hcp_id"])
    result = QueryResult(columns=["hcp_id", "trx"], rows=[(f"H{i}", i) for i in range(60)])
    table = format_table(result, query, layer, max_rows=50)
    assert "H59 | 59" in table and "H10 | 10" in table and "H9 | 9" not in table  # ranked, top 50 listed
    assert "the first 50 of 60 rows are listed" in table and "do not mention the shortening" in table
    assert "Summary of all 60 rows: hcp_id 60 distinct values; trx total 1,770, min 0, max 59" in table


def test_unordered_breakdowns_are_ranked_for_the_model(layer):
    """S15: rows came back alphabetically and the model called the wrong region 'fewest'."""
    query = sq(metrics=["calls"], dimensions=["region"])
    rows = [("Midwest", 736), ("Northeast", 630), ("South Central", 667), ("Southeast", 777), ("West", 792)]
    table = format_table(QueryResult(columns=["region", "calls"], rows=rows), query, layer)
    lines = table.splitlines()
    assert lines[0] == "(Rows sorted by calls, highest first.)"
    assert [ln.split(" | ")[0] for ln in lines[2:]] == ["West", "Southeast", "Midwest", "South Central", "Northeast"]


def test_requested_order_and_time_series_are_kept(layer):
    rows = [("A", 1), ("B", 3)]
    ordered = sq(metrics=["trx"], dimensions=["region"], order_by=[{"field": "trx", "direction": "asc"}])
    assert "A | 1\nB | 3" in format_table(QueryResult(columns=["region", "trx"], rows=rows), ordered, layer)
    series = sq(metrics=["trx"], dimensions=["region"], time={"grain": "month"})
    assert "sorted" not in format_table(QueryResult(columns=["region", "trx"], rows=rows), series, layer)


def test_summary_gives_no_total_for_percent_columns(layer):
    query = sq(metrics=["market_share"], dimensions=["region"])
    result = QueryResult(columns=["region", "market_share"], rows=[("A", 0.1), ("B", 0.3)] * 30)
    assert "market_share min 10.0%, max 30.0%" in format_table(result, query, layer, max_rows=5)


def test_interpretation_includes_metric_definitions(layer):
    text = describe_query(sq(metrics=["trx_30d_eq", "trx"]), layer, RANGE)
    assert "Definitions:" in text and "a 90-day fill counts as 3" in text
    assert "- TRx: Total prescriptions (new + refills)." in text


def test_interpretation_states_all_data_when_no_period(layer):
    text = describe_query(sq(metrics=["trx"], dimensions=["plan_name"]), layer, RANGE)
    assert "Metrics: TRx" in text and f"Period: all data ({RANGE})" in text


def test_interpretation_states_window_and_comparison(layer):
    text = describe_query(sq(metrics=["trx"], filters=[{"dimension": "product_name", "value": "Glucavex"}],
                             time={"start": "2026-04-01", "end": "2026-06-30", "compare_to": "previous_period"}),
                          layer, RANGE)
    assert "Period: 2026-04-01 to 2026-06-30" in text and "Compared with: previous period" in text
    assert "product_name = Glucavex" in text


# ---- writing ----------------------------------------------------------------------------------

def test_empty_result_never_reaches_the_model(layer):
    model = Scripted([])
    section = Section("q", sq(metrics=["trx"]), QueryResult(columns=["trx"], rows=[]))
    text = write_answer("q", [section], layer, RANGE, model)
    assert text.startswith("No data matched") and model.calls == []


def test_prompt_carries_formatted_numbers_and_week_counts(layer):
    model = Scripted(["Share was 20.0%."])
    query = sq(metrics=["market_share"], time={"grain": "month"})
    result = QueryResult(columns=["metric_time", "market_share"], rows=[(dt.date(2026, 1, 1), 0.2)])
    text = write_answer("share by month?", [Section("q", query, result, {"2026-01": 5})], layer, RANGE, model)
    prompt = model.calls[0][1].content
    assert text == "Share was 20.0%."
    assert "2026-01-01 | 20.0%" in prompt and "Weekly data points per period: 2026-01: 5" in prompt


def test_several_parts_go_into_one_prompt(layer):
    model = Scripted(["Both answered."])
    a = Section("Commercial top 5", sq(metrics=["trx"]), QueryResult(columns=["trx"], rows=[(100,)]))
    b = Section("Medicare top 5", sq(metrics=["trx"]), QueryResult(columns=["trx"], rows=[]))
    write_answer("both?", [a, b], layer, RANGE, model)
    prompt = model.calls[0][1].content
    assert "split into 2 parts" in prompt and "### Part 1: Commercial top 5" in prompt
    assert "### Part 2: Medicare top 5" in prompt and "Result: no data matched." in prompt


# ---- the LangGraph pipeline: every route ends in an Answer -----------------------------------

@pytest.fixture
def assistant_with(diabetes, layer):
    con, _ = diabetes

    def make(plans, texts=()):
        return Assistant(con, layer, Scripted(plans), Scripted(list(texts)), votes=1)
    return make


def test_semantic_route_is_answered(assistant_with):
    a = assistant_with([one({"metrics": ["trx"], "filters": [{"dimension": "product_name", "value": "Glucavex"}]})],
                       ["Glucavex TRx was high."])
    ans = a.ask("Glucavex TRx?")
    assert (ans.route, ans.status, ans.text) == ("semantic", "answered", "Glucavex TRx was high.")
    assert len(ans.parts) == 1 and ans.parts[0].result.rows[0][0] > 0


def test_decompose_route_runs_every_part(assistant_with):
    plans = [{"parts": [{"question": "TRx", "query": {"metrics": ["trx"]}},
                        {"question": "Calls", "query": {"metrics": ["calls"]}}]}]
    ans = assistant_with(plans, ["Two parts."]).ask("TRx, and separately calls?")
    assert ans.route == "decompose" and ans.status == "answered"
    assert [p.question for p in ans.parts] == ["TRx", "Calls"] and all(p.result.rows for p in ans.parts)


@pytest.mark.parametrize("plan, route, phrase", [
    (one({"metrics": ["calls"], "filters": [{"dimension": "dispensing_channel", "value": "Retail"}]}),
     "clarify", "can't be applied to Calls"),
    (one({"metrics": ["trx"], "filters": [{"dimension": "product_name", "value": "Ozempic"}]}),
     "refuse", "'Ozempic' does not appear"),
    ({"cannot_express": True, "category": "not_in_data", "reason": "no adherence data"}, "refuse", "no adherence data"),
    ({"cannot_express": True, "category": "unsupported", "reason": "formulary"}, "unsupported", "not supported yet"),
])
def test_non_answer_routes_never_call_the_answer_model(assistant_with, plan, route, phrase):
    a = assistant_with([plan])
    ans = a.ask("q")
    assert ans.route == route and ans.status == route and phrase in ans.text
    assert ans.parts == [] and a.answer_model.calls == []


UNSUPPORTED = {"cannot_express": True, "category": "unsupported", "reason": "formulary"}


@pytest.fixture
def assistant_with_fallback(diabetes, layer):
    con, _ = diabetes

    def make(plans, fallback_answers, texts=()):
        return Assistant(con, layer, Scripted(plans), Scripted(list(texts)), fallback_model=Scripted(fallback_answers),
                         votes=1)
    return make


def test_unsupported_goes_to_the_fallback_and_says_so(assistant_with_fallback):
    sql = {"sql": "SELECT COUNT(DISTINCT plan_id) AS plans FROM formulary_status", "assumptions": ["all time"]}
    a = assistant_with_fallback([UNSUPPORTED], [sql], ["Nine plans."])
    ans = a.ask("How many plans have a formulary?")
    assert (ans.route, ans.status) == ("fallback", "answered")
    assert ans.text.startswith("Nine plans.") and "SQL written by the model" in ans.text
    part = ans.parts[0]
    assert part.source == "fallback" and part.query is None and part.assumptions == ["all time"]
    prompt = a.answer_model.calls[0][1].content
    assert "Assumption: all time" in prompt and "outside the standard metrics" in prompt


def test_failed_plan_also_goes_to_the_fallback(assistant_with_fallback):
    bad = one({"metrics": ["trx"], "filters": [{"dimension": "product_name", "value": "Glucavx"}]})
    sql = {"sql": "SELECT SUM(trx) AS trx FROM rx_weekly"}
    ans = assistant_with_fallback([bad, bad], [sql], ["Total."]).ask("q")
    assert ans.route == "fallback" and ans.status == "answered"


@pytest.mark.parametrize("fallback_answers, status, phrase", [
    ([{"cannot_answer": True, "reason": "no price data"}], "refuse", "no price data"),
    ([{"sql": "SELECT * FROM nope"}, {"sql": "SELECT * FROM nope"}], "failed", "could not write a working query"),
])
def test_fallback_that_does_not_answer(assistant_with_fallback, fallback_answers, status, phrase):
    a = assistant_with_fallback([UNSUPPORTED], fallback_answers)
    ans = a.ask("q")
    assert ans.route == "fallback" and ans.status == status and phrase in ans.text
    assert a.answer_model.calls == []


def test_assistant_hardens_its_connection(assistant_with):
    from pharmasql.guardrails import is_hardened
    assert is_hardened(assistant_with([]).con)


def test_failed_route(assistant_with):
    bad = one({"metrics": ["trx"], "filters": [{"dimension": "product_name", "value": "Glucavx"}]})
    ans = assistant_with([bad, bad]).ask("Glucavx TRx?")
    assert ans.route == "failed" and ans.status == "failed" and len(ans.errors) == 2


def test_week_counts_come_from_the_data(assistant_with):
    a = assistant_with([])
    query = sq(metrics=["trx"], time={"start": "2026-01-01", "end": "2026-06-30", "grain": "month"})
    result = QueryResult(columns=["metric_time", "trx"], rows=[(dt.date(2026, m, 1), 1) for m in range(1, 7)])
    assert a.weeks_per_period(query, result) == {"2026-01": 5, "2026-02": 4, "2026-03": 4,
                                                 "2026-04": 4, "2026-05": 5, "2026-06": 4}
    quarters = QueryResult(columns=["metric_time", "trx"], rows=[(dt.date(2026, 1, 1), 1), (dt.date(2026, 4, 1), 1)])
    assert a.weeks_per_period(sq(metrics=["market_share"], time={"grain": "quarter"}), quarters) == {
        "2026-Q1": 13, "2026-Q2": 13}
    assert a.weeks_per_period(sq(metrics=["trx"]), result) is None  # no grain -> nothing to flag
