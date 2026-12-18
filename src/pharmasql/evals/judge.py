"""Answer judge: does the final answer TEXT say what a correct answer must say?

What goes in:   the question, the system's answer text, and the golden item's key_facts (+ notes)
What comes out: a Judgement: one verdict per key fact (met / not met + a short reason) and a score
Who calls it:   the eval runner, for systems that produce answers (run_eval --system assistant)

Why it exists: execution accuracy compares SQL results, which is too strict when a question has
several valid readings (H05 "any time in 2025" vs "as of year end") and says nothing about
clarify / refuse answers or about whether the answer states its assumptions. Key facts cover
all of that, and they are checked against the data by tests/test_golden_set.py.

The judge is a model (configured as the "judge" job in config/models.yaml), so it can be wrong:
- it grades one fact at a time and must give a reason, so verdicts can be audited in MLflow
- it is told to be strict about numbers and named items, lenient about wording
- swap it to a different provider later so Claude does not grade Claude (one line in the config)
"""

from __future__ import annotations

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

INSTRUCTIONS = """\
You grade answers from a pharma commercial analytics assistant against a list of key facts that a
correct answer must contain. Grade each key fact separately.

A key fact is MET when the answer states it, or something clearly equivalent:
- Numbers and named items must match (rounding is fine: 0.2017 ~ "20.2%" ~ "about 20%").
  A different number, a different winner or a different ranking is NOT met.
- Wording may differ freely ("Commercial is largest" meets "Commercial largest, then Medicare Part D"
  only if Medicare Part D is also named second).
- Facts about behaviour ("asks which reading is meant", "does not invent a number", "states the
  period used") are met when the answer behaves that way.
- A fact phrased as a description of the result ("five regions ranked by NBRx", "a percentage")
  is met when the answer gives that kind of result.
- When a fact offers alternatives ("as of year end, or any time in 2025"), either one is enough.

Use the notes only to understand what the question was testing. Do not reward an answer for
facts that are not on the list, and do not penalise extra correct detail.
Give a one-sentence reason for every verdict, quoting the answer where you can."""


class FactVerdict(BaseModel):
    fact: str = Field(description="The key fact, copied exactly")
    met: bool
    reason: str = Field(description="One sentence; quote the answer where possible")


class Judgement(BaseModel):
    verdicts: list[FactVerdict]

    @property
    def score(self) -> float:
        return sum(v.met for v in self.verdicts) / len(self.verdicts) if self.verdicts else 0.0

    def missed(self) -> list[str]:
        return [v.fact for v in self.verdicts if not v.met]


class AnswerJudge:
    def __init__(self, model):
        self.model = model.with_structured_output(Judgement, method="json_schema")
        self.system = SystemMessage(content=[{"type": "text", "text": INSTRUCTIONS,
                                              "cache_control": {"type": "ephemeral"}}])

    def judge(self, question: str, answer: str, key_facts: list[str], notes: str | None = None) -> Judgement:
        facts = "\n".join(f"{k}. {f}" for k, f in enumerate(key_facts, 1))
        prompt = (f"Question:\n{question}\n\nAnswer to grade:\n{answer}\n\nKey facts ({len(key_facts)}):\n{facts}"
                  + (f"\n\nNotes for the grader:\n{notes}" if notes else ""))
        judgement: Judgement = self.model.invoke([self.system, HumanMessage(prompt)])
        # one verdict per key fact, in order: the model must not drop, merge or invent facts
        if len(judgement.verdicts) != len(key_facts):
            raise ValueError(f"judge returned {len(judgement.verdicts)} verdicts for {len(key_facts)} key facts")
        for verdict, fact in zip(judgement.verdicts, key_facts):
            verdict.fact = fact
        return judgement
