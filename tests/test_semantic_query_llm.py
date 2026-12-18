"""The question -> SemanticQuery step, with a scripted stand-in model (no API calls, no cost):
retry on compiler errors, stop on cannot_express, give up after the retry, stable cached prompt."""

from pathlib import Path

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from pharmasql.llm import GenerationFailed, SemanticQueryGenerator, build_system_prompt, describe_data_range
from pharmasql.semantic import SemanticQuery, build_value_index, load_layer

ROOT = Path(__file__).resolve().parents[1]


class ScriptedModel:
    """Plays back prepared SemanticQuery answers and records the messages it was sent."""

    def __init__(self, answers: list[dict]):
        self.answers = list(answers)
        self.calls: list[list] = []

    def with_structured_output(self, schema, method, include_raw):
        assert method == "json_schema" and include_raw
        return self

    def invoke(self, messages):
        self.calls.append(list(messages))
        answer = self.answers.pop(0)
        return {"raw": AIMessage(content=str(answer)), "parsed": SemanticQuery.model_validate(answer),
                "parsing_error": None}


@pytest.fixture(scope="module")
def setup(diabetes):
    con, _ = diabetes
    layer = load_layer(ROOT / "semantic_layers" / "diabetes.yaml")
    return con, layer, build_value_index(con, layer), describe_data_range(con, layer)


def generator(setup, answers):
    _, layer, index, data_range = setup
    model = ScriptedModel(answers)
    return SemanticQueryGenerator(layer, index, model, data_range), model


GOOD = {"metrics": ["trx"], "filters": [{"dimension": "product_name", "value": "Glucavex"}]}
TYPO = {"metrics": ["trx"], "filters": [{"dimension": "product_name", "value": "Glucavx"}]}


def test_first_answer_compiles(setup):
    gen, model = generator(setup, [GOOD])
    result = gen.generate("Glucavex TRx?")
    assert result.attempts == 1 and result.sql and result.errors == []
    con = setup[0]
    assert con.execute(result.sql).fetchone()[0] > 0


def test_compiler_errors_are_sent_back_once(setup):
    gen, model = generator(setup, [TYPO, GOOD])
    result = gen.generate("Glucavx TRx?")
    assert result.attempts == 2 and result.sql
    retry_message = model.calls[1][-1]
    assert isinstance(retry_message, HumanMessage) and "Did you mean: Glucavex?" in retry_message.content
    assert isinstance(model.calls[1][-2], AIMessage)  # the model sees its own rejected answer


def test_gives_up_after_the_retry(setup):
    gen, _ = generator(setup, [TYPO, TYPO])
    with pytest.raises(GenerationFailed) as e:
        gen.generate("Glucavx TRx?")
    assert e.value.generation.attempts == 2 and len(e.value.generation.errors) == 2


def test_cannot_express_returns_no_sql(setup):
    gen, model = generator(setup, [{"cannot_express": True, "reason": "needs set logic"}])
    result = gen.generate("Who wrote Normaglyn but not Glucavex?")
    assert result.cannot_express and result.sql is None and len(model.calls) == 1


def test_prompt_has_catalogue_values_and_dates(setup):
    _, layer, index, data_range = setup
    prompt = build_system_prompt(layer, index, data_range)
    assert "- market_share (TRx market share, ratio)" in prompt
    assert "product_name: Dapravex, Glucavex, Normaglyn, Sitrova" in prompt
    assert "rx_weekly 2024-07-05 to 2026-06-26 (weekly)" in prompt
    assert prompt == build_system_prompt(layer, index, data_range)  # byte-identical -> cacheable


def test_system_prompt_is_marked_for_caching(setup):
    gen, _ = generator(setup, [])
    assert gen.system.content[0]["cache_control"] == {"type": "ephemeral"}
