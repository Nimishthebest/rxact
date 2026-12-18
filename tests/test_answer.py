"""The answer step, with scripted stand-in models (no API calls): numbers are formatted before the
model sees them, empty results never reach the model, week counts come from the data, and the
Assistant reports every outcome without crashing."""

import datetime as dt
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

from pharmasql.assistant import Assistant
from pharmasql.evals import QueryResult
from pharmasql.llm.answer import describe_query, format_table, format_value, write_answer
from pharmasql.semantic import SemanticQuery, load_layer

ROOT = Path(__file__).resolve().parents[1]
RANGE = "rx_weekly 2024-07-05 to 2026-06-26 (weekly)"


class Scripted:
    """Stand-in chat model: plays back answers, records what it was sent."""

    def __init__(self, answers):
        self.answers, self.calls = list(answers), []

    def with_structured_output(self, schema, method, include_raw):
        return self

    def invoke(self, messages):
        self.calls.append(messages)
        answer = self.answers.pop(0)
        if isinstance(answer, dict):  # a SemanticQuery for the query model
            return {"raw": AIMessage(content=str(answer)), "parsed": SemanticQuery.model_validate(answer),
                    "parsing_error": None}
        return AIMessage(content=answer)


@pytest.fixture(scope="module")
def layer():
    return load_layer(ROOT / "semantic_layers" / "diabetes.yaml")


def sq(**kw):
    return SemanticQuery.model_validate(kw)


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


def test_long_tables_are_cut_with_a_note(layer):
    query = sq(metrics=["trx"], dimensions=["hcp_id"])
    result = QueryResult(columns=["hcp_id", "trx"], rows=[(f"H{i}", i) for i in range(60)])
    assert "10 more rows not shown" in format_table(result, query, layer, max_rows=50)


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
    text = write_answer("q", sq(metrics=["trx"]), QueryResult(columns=["trx"], rows=[]), layer, RANGE, model)
    assert text.startswith("No data matched") and model.calls == []


def test_prompt_carries_formatted_numbers_and_week_counts(layer):
    model = Scripted(["Share was 20.0%."])
    query = sq(metrics=["market_share"], time={"grain": "month"})
    result = QueryResult(columns=["metric_time", "market_share"], rows=[(dt.date(2026, 1, 1), 0.2)])
    text = write_answer("share by month?", query, result, layer, RANGE, model, period_weeks={"2026-01": 5})
    prompt = model.calls[0][1].content
    assert text == "Share was 20.0%."
    assert "2026-01-01 | 20.0%" in prompt and "Weekly data points per period: 2026-01: 5" in prompt


# ---- the whole governed path ------------------------------------------------------------------

@pytest.fixture
def assistant_with(diabetes, layer):
    con, _ = diabetes

    def make(query_answers, text_answers=()):
        return Assistant(con, layer, Scripted(query_answers), Scripted(list(text_answers)))
    return make


def test_answered(assistant_with):
    a = assistant_with([{"metrics": ["trx"], "filters": [{"dimension": "product_name", "value": "Glucavex"}]}],
                       ["Glucavex TRx was high."])
    ans = a.ask("Glucavex TRx?")
    assert ans.status == "answered" and ans.text == "Glucavex TRx was high."
    assert ans.sql and ans.result.rows[0][0] > 0


def test_cannot_express_is_reported(assistant_with):
    ans = assistant_with([{"cannot_express": True, "reason": "no adherence data"}]).ask("Adherence?")
    assert ans.status == "cannot_express" and "no adherence data" in ans.text and ans.sql is None


def test_failed_generation_is_reported(assistant_with):
    bad = {"metrics": ["trx"], "filters": [{"dimension": "product_name", "value": "Ozempic"}]}
    ans = assistant_with([bad, bad]).ask("Ozempic TRx?")
    assert ans.status == "failed" and "does not exist" in ans.text and len(ans.errors) == 2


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
