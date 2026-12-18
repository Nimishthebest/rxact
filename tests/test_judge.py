"""The answer judge and the runner's grading stage, with a scripted stand-in judge model (no API):
one verdict per key fact, scores add up correctly, and only items with answers + key facts are judged."""

from pathlib import Path

import pytest

from pharmasql.evals import AnswerJudge, Judgement, SystemOutput, load_golden, run_eval, summarise

ROOT = Path(__file__).resolve().parents[1]


class ScriptedJudge:
    """Stand-in model: marks a fact met when its first word appears in the answer."""

    def __init__(self, drop_one: bool = False):
        self.prompts, self.drop_one = [], drop_one

    def with_structured_output(self, schema, method):
        assert schema is Judgement and method == "json_schema"
        return self

    def invoke(self, messages):
        prompt = messages[1].content
        self.prompts.append(prompt)
        answer = prompt.split("Answer to grade:\n")[1].split("\n\nKey facts")[0].lower()
        facts = [line.split(". ", 1)[1] for line in prompt.split("Key facts")[1].split(":\n", 1)[1].split("\n\n")[0].splitlines()]
        verdicts = [{"fact": f"(paraphrased) {f}", "met": f.split()[0].lower() in answer, "reason": "r"} for f in facts]
        return Judgement.model_validate({"verdicts": verdicts[:-1] if self.drop_one else verdicts})


def test_scores_and_missed_facts():
    j = AnswerJudge(ScriptedJudge()).judge("q?", "Northeast is highest", ["Northeast highest", "West lowest"], "a note")
    assert j.score == 0.5 and j.missed() == ["West lowest"]
    assert [v.fact for v in j.verdicts] == ["Northeast highest", "West lowest"]  # facts restored exactly


def test_prompt_carries_question_answer_facts_and_notes():
    model = ScriptedJudge()
    AnswerJudge(model).judge("Which region?", "Northeast", ["Northeast highest"], "watch the denominator")
    p = model.prompts[0]
    assert "Question:\nWhich region?" in p and "Answer to grade:\nNortheast" in p
    assert "1. Northeast highest" in p and "Notes for the grader:\nwatch the denominator" in p


def test_a_dropped_verdict_is_an_error():
    with pytest.raises(ValueError, match="1 verdicts for 2 key facts"):
        AnswerJudge(ScriptedJudge(drop_one=True)).judge("q", "a", ["one fact", "two fact"])


def test_runner_grades_answers_and_summarises(diabetes):
    con, _ = diabetes
    _, items = load_golden(ROOT / "evals" / "golden" / "diabetes.yaml")
    items = [i for i in items if i.id in ("S08", "R01", "H01")]

    def system(question):  # S08 right, R01 wrong, H01 gives no answer text
        if question.startswith("What is Glucavex market share by region"):
            return SystemOutput(answer="Northeast highest at 25%, West lowest at 12.5%.", route="semantic")
        if "adherence" in question:
            return SystemOutput(answer="Adherence is 72%.", route="semantic")
        return SystemOutput(route="clarify")

    results = {r.id: r for r in run_eval(system, items, con, workers=2, judge=AnswerJudge(ScriptedJudge()))}
    assert results["S08"].judgement.score == 1.0
    assert results["R01"].judgement.score < 1.0
    assert results["H01"].judgement is None  # nothing to grade
    summary = summarise(list(results.values()))
    assert summary["n_judged"] == 2
    assert summary["answer_quality"] == pytest.approx((1.0 + results["R01"].judgement.score) / 2)
    assert summary["answer_quality_semantic"] == 1.0 and summary["answers_fully_correct"] == 0.5
    row = results["R01"].row()
    assert row["answer"] == "Adherence is 72%." and row["facts_missed"] and "MISS" in row["judge_reasons"]
