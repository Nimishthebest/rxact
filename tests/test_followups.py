"""Follow-up questions with scripted stand-in models (no API calls): when the rewrite step runs, what
it shows the model, what reaches the planner, and that the follow-up golden sets match the data."""

from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

from pharmasql.assistant import Assistant
from pharmasql.evals import load_golden, run_eval
from pharmasql.evals.runner import SystemOutput
from pharmasql.llm import Interpretation
from pharmasql.llm.rewrite import MAX_ANSWER_CHARS, MAX_TURNS, QuestionRewriter, RewriteOutput, Turn, format_chat
from pharmasql.semantic import load_layer

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "evals" / "golden"
CHAT = [Turn(question="Glucavex TRx by region in Q2 2026?", answer="Midwest led with 300.")]
COMPLETE = "Glucavex TRx by region in Q1 2026?"


class Scripted:
    def __init__(self, answers):
        self.answers, self.calls, self.schema = list(answers), [], Interpretation

    def with_structured_output(self, schema, method, include_raw):
        self.schema = schema
        return self

    def invoke(self, messages):
        self.calls.append(messages)
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        if a is None:
            return {"raw": AIMessage(content=""), "parsed": None, "parsing_error": "bad json"}
        if isinstance(a, dict):
            return {"raw": AIMessage(content=str(a)), "parsed": self.schema.model_validate(a), "parsing_error": None}
        return AIMessage(content=a)


# ---- the rewriter -------------------------------------------------------------------------------

def test_first_question_makes_no_model_call():
    model = Scripted([])
    r = QuestionRewriter(model).rewrite("  TRx?", [])
    assert r.question == "  TRx?" and r.understood_as is None and model.calls == []


def test_follow_up_becomes_the_complete_question():
    model = Scripted([{"stands_alone": False, "complete_question": COMPLETE}])
    r = QuestionRewriter(model).rewrite("What about Q1?", CHAT)
    assert r.question == r.understood_as == COMPLETE and r.error is None
    prompt = model.calls[0][1].content
    assert "Midwest led with 300." in prompt and prompt.endswith("New message: What about Q1?")


@pytest.mark.parametrize("reply, error", [
    ({"stands_alone": True, "complete_question": "Calls in 2025 for Glucavex?"}, None),  # its copy is ignored
    ({"stands_alone": False, "complete_question": "  "}, None),
    ({"stands_alone": False, "complete_question": "calls in 2025?"}, None),                # nothing changed
    (None, "invalid reply"),
    (RuntimeError("sk-ant-123"), "RuntimeError"),
])
def test_otherwise_the_users_own_words_are_used(reply, error):
    r = QuestionRewriter(Scripted([reply])).rewrite("Calls in 2025?", CHAT)
    assert r.question == "Calls in 2025?" and r.understood_as is None
    assert (error is None and r.error is None) or (error in r.error and "sk-ant" not in r.error)


def test_chat_is_limited_to_recent_turns_and_short_answers():
    turns = [Turn(question=f"q{i}", answer="x" * (MAX_ANSWER_CHARS + 500)) for i in range(MAX_TURNS + 3)]
    turns[-1].understood_as = "the full question"
    text = format_chat(turns)
    assert "User: q2\n" not in text and "User: q3\n" in text and text.count("[shortened]") == MAX_TURNS
    assert "(understood as: the full question)" in text


# ---- through the pipeline -----------------------------------------------------------------------

@pytest.fixture(scope="module")
def layer():
    return load_layer(ROOT / "semantic_layers" / "diabetes.yaml")


PLAN = {"parts": [{"question": "q", "query": {"metrics": ["trx"], "dimensions": ["region"]}}]}


def make(diabetes, layer, rewrites, plans=(PLAN,), texts=("ok",)):
    planner, answer, rewriter = Scripted(plans), Scripted(texts), Scripted(rewrites)
    return Assistant(diabetes[0], layer, planner, answer, votes=1, rewrite_model=rewriter), planner, answer, rewriter


def test_every_later_step_works_on_the_complete_question(diabetes, layer):
    a, planner, answer, _ = make(diabetes, layer, [{"stands_alone": False, "complete_question": COMPLETE}])
    ans = a.ask("What about Q1?", history=CHAT)
    assert (ans.question, ans.understood_as, ans.status) == ("What about Q1?", COMPLETE, "answered")
    assert planner.calls[0][1].content == COMPLETE
    assert COMPLETE in answer.calls[0][1].content and "What about Q1?" not in answer.calls[0][1].content


def test_without_history_nothing_changes(diabetes, layer):
    a, planner, _, rewriter = make(diabetes, layer, [])
    ans = a.ask("TRx by region?")
    assert ans.understood_as is None and rewriter.calls == [] and planner.calls[0][1].content == "TRx by region?"


def test_a_clarifying_reply_also_shows_how_it_was_understood(diabetes, layer):
    refuse = {"cannot_express": True, "category": "not_in_data", "reason": "no cost data"}
    a, *_ = make(diabetes, layer, [{"stands_alone": False, "complete_question": "Glucavex cost?"}], [refuse])
    ans = a.ask("and the cost?", history=CHAT)
    assert ans.status == "refuse" and ans.understood_as == "Glucavex cost?" and ans.question == "and the cost?"


def test_a_failed_rewrite_is_recorded_and_the_question_still_answered(diabetes, layer):
    a, *_ = make(diabetes, layer, [RuntimeError("x")])
    ans = a.ask("TRx by region?", history=CHAT)
    assert ans.status == "answered" and ans.errors == ["follow-up step failed: RuntimeError"]


def test_history_needs_a_rewrite_model(diabetes, layer):
    with pytest.raises(ValueError, match="rewrite_model"):
        Assistant(diabetes[0], layer, Scripted([]), Scripted([]), votes=1).ask("What about Q1?", history=CHAT)


# ---- the follow-up golden sets ------------------------------------------------------------------

@pytest.mark.parametrize("dataset", ["diabetes", "immunology"])
def test_golden_follow_ups_run_and_match_their_facts(dataset, request):
    con, _ = request.getfixturevalue(dataset)
    _, items = load_golden(GOLDEN / f"{dataset}_followups.yaml")
    assert len({i.id for i in items}) == len(items)
    rows = {}
    for i in items:
        assert i.history and i.standalone and i.key_facts, i.id
        assert (i.gold_sql is None) == (i.expected_path == "refuse"), i.id
        assert (i.standalone == i.question) == (i.category == "new_question"), i.id
        if i.gold_sql:
            rows[i.id] = con.execute(i.gold_sql).fetchall()
            assert rows[i.id], i.id
    if dataset == "diabetes":
        assert (rows["FU01"][0][0], rows["FU01"][-1][0]) == ("Northeast", "West")
        assert [round(rows["FU01"][k][1], 2) for k in (0, -1)] == [0.24, 0.14]
        assert (rows["FU02"][0][0], rows["FU02"][-1][0]) == ("Northeast - MA", "Northeast - NJ")
        assert {r[0] for r in rows["FU03"]} == {"West A", "West B"}
        assert [rows[k][0][0] for k in ("FU04", "FU05", "FU06", "FU08", "FU10", "FU13")] == [995, 445, 3517, 259, 2791, 217]
        assert rows["FU07"][0] == ("Primary Care", 1408) and rows["FU07"][-1] == ("Nephrology", 129)
        assert rows["FU09"] == [("In-Person", 2167), ("Virtual", 1073), ("Lunch & Learn", 362)]
        assert rows["FU14"][0] == ("Midwest - IL", 91) and len(rows["FU14"]) == 5
        assert rows["FU11"] == [("Summitline PPO",)]
    else:
        assert (rows["IU01"][0][0], rows["IU01"][-1][0]) == ("West", "South")
        assert [round(rows["IU01"][k][1], 2) for k in (0, -1)] == [0.25, 0.16]
        assert rows["IU02"] == [("In-Person", 490), ("Remote", 225), ("Email", 119)]
        assert rows["IU03"] == [("Harbor Point Employer Plan",)]
        assert rows["IU04"] == [(3564,)] and rows["IU06"] == [(5478,)] and rows["IU07"] == [(5328,)]
        assert rows["IU05"][0][0] == "Specialty" and sum(r[1] for r in rows["IU05"]) == 506
        assert rows["IU05"][0][1] > 0.7 * 506


def test_eval_passes_history_and_the_judge_sees_the_standalone_question(diabetes):
    _, items = load_golden(GOLDEN / "diabetes_followups.yaml")
    seen = {}

    class Judge:
        def judge(self, question, answer, key_facts, notes):
            seen["judged"] = question
            raise RuntimeError("stop here")

    def system(question, history=()):
        seen["asked"], seen["turns"] = question, len(history)
        return SystemOutput(answer="text", route="semantic")

    run_eval(system, [items[0]], diabetes[0], judge=Judge())
    assert seen == {"asked": "What about Q1?", "turns": 1, "judged": items[0].standalone}
