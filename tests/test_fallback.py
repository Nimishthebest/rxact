"""The SQL fallback writer, with a scripted stand-in model (no API calls): it only runs on a
hardened connection, retries once with the database's error, and records what it assumed."""

from pathlib import Path

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from pharmasql.guardrails import harden_connection
from pharmasql.ingest import connect
from pharmasql.llm.fallback import FallbackSQL, FallbackSQLWriter
from pharmasql.llm.semantic_query import describe_data_range
from pharmasql.semantic import load_layer

ROOT = Path(__file__).resolve().parents[1]
GOOD = {"sql": "SELECT COUNT(DISTINCT plan_id) AS plans FROM formulary_status WHERE formulary_tier = 'Preferred'",
        "assumptions": ["any time in the data"]}


class Scripted:
    def __init__(self, answers):
        self.answers, self.calls = list(answers), []

    def with_structured_output(self, schema, method, include_raw):
        assert schema is FallbackSQL and method == "json_schema"
        return self

    def invoke(self, messages):
        self.calls.append(list(messages))
        answer = self.answers.pop(0)
        return {"raw": AIMessage(content=str(answer)), "parsed": FallbackSQL.model_validate(answer),
                "parsing_error": None}


@pytest.fixture(scope="module")
def layer():
    return load_layer(ROOT / "semantic_layers" / "diabetes.yaml")


@pytest.fixture(scope="module")
def con(diabetes):
    return harden_connection(diabetes[0])


def writer(con, layer, answers):
    model = Scripted(answers)
    return FallbackSQLWriter(con, layer, model, describe_data_range(con, layer)), model


def test_refuses_an_unhardened_connection(layer):
    with pytest.raises(ValueError, match="not hardened"):
        FallbackSQLWriter(connect(), layer, Scripted([]), "x")


def test_answers_and_keeps_assumptions(con, layer):
    w, _ = writer(con, layer, [GOOD])
    res = w.answer("How many plans prefer anything?")
    assert res.status == "answered" and res.attempts == 1
    assert res.result.columns == ["plans"] and res.result.rows[0][0] > 0
    assert res.assumptions == ["any time in the data"]


@pytest.mark.parametrize("first, problem", [
    ({"sql": "DROP TABLE formulary_status"}, "not a query"),
    ({"sql": "SELECT * FROM no_such_table"}, "CatalogException"),
    ({"sql": "SELECT * FROM read_csv('C:/Windows/win.ini')"}, "Permission"),
])
def test_bad_sql_is_sent_back_once(con, layer, first, problem):
    w, model = writer(con, layer, [first, GOOD])
    res = w.answer("q")
    assert res.status == "answered" and res.attempts == 2 and problem in res.errors[0]
    retry = model.calls[1][-1]
    assert isinstance(retry, HumanMessage) and problem in retry.content


def test_gives_up_after_the_retry(con, layer):
    bad = {"sql": "SELECT * FROM no_such_table"}
    res = writer(con, layer, [bad, bad])[0].answer("q")
    assert res.status == "failed" and len(res.errors) == 2 and res.result is None


def test_cannot_answer(con, layer):
    res = writer(con, layer, [{"cannot_answer": True, "reason": "no price data"}])[0].answer("Price?")
    assert res.status == "cannot_answer" and res.reason == "no price data"


def test_prompt_has_values_joins_and_definitions(con, layer):
    w, _ = writer(con, layer, [])
    prompt = w.system.content[0]["text"]
    assert "formulary_tier VARCHAR ['Non-Preferred', 'Not Covered', 'Preferred']" in prompt
    assert "- rx_weekly.hcp_id = hcp_master.hcp_id" in prompt
    assert "start <= D AND (end IS NULL OR end >= D)" in prompt and "2099-12-31" in prompt  # generic, any dataset
    assert "is_our_brand = product_master.is_promoted_brand = 'Y'" in prompt
    assert w.system.content[0]["cache_control"] == {"type": "ephemeral"}
