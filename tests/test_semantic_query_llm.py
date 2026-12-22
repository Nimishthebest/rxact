"""The planner (question -> Plan), with a scripted stand-in model (no API calls, no cost).
The LLM's Interpretation is scripted; what is tested is OUR code: compiling, retrying, and the
routing rules (which route follows from which LLM output or compiler issue)."""

from pathlib import Path

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from pharmasql.llm import Interpretation, SemanticQueryGenerator, build_system_prompt, describe_data_range
from pharmasql.semantic import build_value_index, load_layer

ROOT = Path(__file__).resolve().parents[1]


class ScriptedModel:
    """Plays back prepared Interpretations and records the messages it was sent."""

    def __init__(self, answers: list[dict]):
        self.answers = list(answers)
        self.calls: list[list] = []

    def with_structured_output(self, schema, method, include_raw):
        assert schema is Interpretation and method == "json_schema" and include_raw
        return self

    def invoke(self, messages):
        self.calls.append(list(messages))
        answer = self.answers.pop(0)
        return {"raw": AIMessage(content=str(answer)), "parsed": Interpretation.model_validate(answer),
                "parsing_error": None}


@pytest.fixture(scope="module")
def setup(diabetes):
    con, _ = diabetes
    layer = load_layer(ROOT / "semantic_layers" / "diabetes.yaml")
    return con, layer, build_value_index(con, layer), describe_data_range(con, layer)


def planner(setup, answers):
    _, layer, index, data_range = setup
    model = ScriptedModel(answers)
    return SemanticQueryGenerator(layer, index, model, data_range), model


def one(query: dict, question: str = "q") -> dict:
    return {"parts": [{"question": question, "query": query}]}


GLUCAVEX = {"dimension": "product_name", "value": "Glucavex"}
GOOD = one({"metrics": ["trx"], "filters": [GLUCAVEX]})
TYPO = one({"metrics": ["trx"], "filters": [{"dimension": "product_name", "value": "Glucavx"}]})


# ---- answerable routes ------------------------------------------------------------------------

def test_one_part_is_semantic(setup):
    p, _ = planner(setup, [GOOD])
    plan = p.plan("Glucavex TRx?")
    assert plan.route == "semantic" and plan.attempts == 1 and len(plan.parts) == 1
    assert setup[0].execute(plan.parts[0].sql).fetchone()[0] > 0


def test_several_parts_is_decompose(setup):
    commercial = {"metrics": ["trx"], "dimensions": ["territory_name"], "limit": 5,
                  "filters": [{"dimension": "payer_channel", "value": "Commercial"}],
                  "order_by": [{"field": "trx"}]}
    medicare = {**commercial, "filters": [{"dimension": "payer_channel", "value": "Medicare Part D"}]}
    p, _ = planner(setup, [{"parts": [{"question": "Commercial", "query": commercial},
                                      {"question": "Medicare", "query": medicare}]}])
    plan = p.plan("top 5 for Commercial and for Medicare?")
    assert plan.route == "decompose" and [x.question for x in plan.parts] == ["Commercial", "Medicare"]


def test_typo_is_retried_with_the_compiler_message(setup):
    p, model = planner(setup, [TYPO, GOOD])
    plan = p.plan("Glucavx TRx?")
    assert plan.route == "semantic" and plan.attempts == 2
    retry = model.calls[1][-1]
    assert isinstance(retry, HumanMessage) and "Did you mean: Glucavex?" in retry.content
    assert isinstance(model.calls[1][-2], AIMessage)  # the model sees its own rejected answer


def test_gives_up_after_the_retry(setup):
    p, _ = planner(setup, [TYPO, TYPO])
    plan = p.plan("Glucavx TRx?")
    assert plan.route == "failed" and plan.attempts == 2 and len(plan.errors) == 2


# ---- routes decided by our code from compiler issues (no retry) -------------------------------

def test_no_join_path_asks_the_user(setup):
    """H01: calls filtered by dispensing channel. A weak system silently drops 'Retail'."""
    h01 = one({"metrics": ["calls"], "filters": [GLUCAVEX, {"dimension": "call_type", "value": "In-Person"},
                                                 {"dimension": "dispensing_channel", "value": "Retail"}]})
    p, model = planner(setup, [h01])
    plan = p.plan("In-person Glucavex calls where the dispenser was Retail?")
    assert plan.route == "clarify" and len(model.calls) == 1 and plan.parts == []
    assert "Dispensing channel can't be applied to Calls" in plan.message
    assert "TRx" in plan.message and "without the dispensing channel condition" in plan.message


def test_unknown_value_without_close_match_is_refused(setup):
    p, model = planner(setup, [one({"metrics": ["trx"], "filters": [{"dimension": "product_name", "value": "Ozempic"}]})])
    plan = p.plan("Ozempic TRx?")
    assert plan.route == "refuse" and len(model.calls) == 1
    assert "'Ozempic' does not appear in product_name" in plan.message and "Glucavex" in plan.message


# ---- routes decided from the LLM's cannot_express category ------------------------------------

@pytest.mark.parametrize("category, route", [
    ("not_in_data", "refuse"), ("off_topic", "refuse"), ("unsupported", "unsupported"), ("ambiguous", "clarify"),
])
def test_cannot_express_categories(setup, category, route):
    p, _ = planner(setup, [{"cannot_express": True, "category": category, "reason": "because",
                            "question_for_user": "Did you mean formulary status or sales?"}])
    plan = p.plan("q")
    assert plan.route == route and plan.parts == []
    if route == "clarify":
        assert plan.message == "Did you mean formulary status or sales?"


@pytest.mark.parametrize("bad", [
    {"cannot_express": True, "reason": "no category"},
    {"parts": []},
    {"parts": [{"question": "q", "query": {"cannot_express": True, "reason": "x"}}]},
])
def test_interpretation_shape_is_enforced(bad):
    with pytest.raises(ValueError):
        Interpretation.model_validate(bad)


# ---- prompt ------------------------------------------------------------------------------------

def test_prompt_has_catalogue_values_and_dates(setup):
    _, layer, index, data_range = setup
    prompt = build_system_prompt(layer, index, data_range)
    assert "- market_share (TRx market share, ratio)" in prompt
    assert "product_name: Dapravex, Glucavex, Normaglyn, Sitrova" in prompt
    assert "rx_weekly 2024-07-05 to 2026-06-26 (weekly)" in prompt
    assert prompt == build_system_prompt(layer, index, data_range)  # byte-identical -> cacheable


def test_prompt_lists_every_loaded_column_and_assumes_none(setup):
    """Whether a cost is in the data is decided by the loaded columns, never by a fixed list of examples."""
    _, layer, index, data_range = setup
    prompt = build_system_prompt(layer, index, data_range)
    assert "formulary_tier" in prompt.split("## Tables and columns")[1]            # no metric or dimension uses it
    rules = prompt.split("## Metrics")[0]
    assert not any(word in rules for word in ("patients", "adherence", "prices", "outcomes"))
    priced = index.model_copy(update={"columns": {**index.columns, "prices": ["product_id", "net_price"]}})
    assert "- prices: product_id, net_price" in build_system_prompt(layer, priced, data_range)


def test_system_prompt_is_marked_for_caching(setup):
    p, _ = planner(setup, [])
    assert p.system.content[0]["cache_control"] == {"type": "ephemeral"}


# ---- majority vote ----------------------------------------------------------------------------

from pharmasql.llm import Plan, VotingPlanner, choose_by_vote  # noqa: E402

REFUSE = {"cannot_express": True, "category": "not_in_data", "reason": "odd reading"}
UNSUPPORTED = {"cannot_express": True, "category": "unsupported", "reason": "formulary"}


@pytest.mark.parametrize("routes, winner", [
    (["semantic", "refuse", "semantic"], "semantic"),          # one odd reading is outvoted
    (["refuse", "refuse", "semantic"], "refuse"),              # a real majority still wins
    (["unsupported", "refuse", "clarify"], "unsupported"),     # no majority: the most helpful route
    (["decompose", "semantic"], "semantic"),
])
def test_choose_by_vote(routes, winner):
    plans = [Plan(question="q", route=r, message=f"plan {k}") for k, r in enumerate(routes)]
    chosen = choose_by_vote(plans)
    assert chosen.route == winner and sum(chosen.votes.values()) == len(routes)
    assert chosen.message == f"plan {routes.index(winner)}"  # the first plan with the winning route


def test_voting_planner_outvotes_an_odd_refusal(setup):
    p, model = planner(setup, [GOOD, REFUSE, GOOD])
    plan = VotingPlanner(p, votes=3).plan("Glucavex TRx?")
    assert plan.route == "semantic" and plan.votes == {"semantic": 2, "refuse": 1}
    assert len(model.calls) == 3 and plan.parts and setup[0].execute(plan.parts[0].sql).fetchone()[0] > 0


def test_voting_planner_keeps_a_real_majority(setup):
    p, _ = planner(setup, [UNSUPPORTED, UNSUPPORTED, REFUSE])
    plan = VotingPlanner(p, votes=3).plan("Which drugs are preferred?")
    assert plan.route == "unsupported" and plan.votes == {"unsupported": 2, "refuse": 1}


def test_one_vote_is_the_plain_planner(setup):
    p, model = planner(setup, [GOOD])
    assert VotingPlanner(p, votes=1).plan("q").route == "semantic" and len(model.calls) == 1
    with pytest.raises(ValueError):
        VotingPlanner(p, votes=0)
