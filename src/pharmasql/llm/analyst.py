"""Analyst step: for hard questions, fetch up to 2 supporting views a senior analyst would add.

What goes in:   the question, the first result(s), and the reasons the CODE flagged it (triggers)
What comes out: an AnalystDecision: up to 2 follow-up questions in plain words, each with its purpose,
                plus a one-line reason (or none: "the result already answers it")
Who calls it:   the Assistant's "analyst" node (LangGraph), only when analysis_triggers() fires

Kept a glass box on purpose:
- WHETHER it runs is decided by code (analysis_triggers), never by a model, and the trigger
  names are recorded on the Answer and in evals.
- The analyst only proposes QUESTIONS. It never writes SQL or numbers. Each follow-up goes through
  the same planner -> compiler (or SQL fallback) -> guardrails as a user question, and its query
  and SQL are kept on the Answer as a "supporting" part, visible with ask.py --show-sql.
- Switched off by not giving the Assistant an analyst model.
"""

from __future__ import annotations

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from pharmasql.semantic.models import SemanticLayer

MAX_FOLLOW_UPS = 2
BIG_GROUP = 8           # breakdowns by dimensions with more values than this are "many groups"
LARGE_RESULT = 50

INSTRUCTIONS = """\
You are a senior pharma commercial analyst reviewing a first query result before it is answered.
Decide whether up to {max_n} extra views would make the answer clearly better. Usually 0 or 1 is enough.

Good reasons for a follow-up:
- A ranking of many groups (territories, reps, HCPs, plans) by raw volume mostly reflects group size:
  a share or mix view (e.g. "Commercial share of each territory's TRx") shows what is distinctive.
- Activity over time across many groups: a compact rate over time (e.g. "in-person share of calls
  by quarter") shows the trend better than hundreds of rows.
- A word that can mean formulary access as well as sales ("preferred", "covered"): the formulary
  view (tier and prior authorisation by plan) completes the answer.
- A premise in the question that the data contradicts: a view that shows the true situation.

Rules
- Each follow-up is ONE plain-English question this data can answer, using the metrics and dimensions
  listed below. Share / mix / percent-of-total and formulary questions are fine (the system can
  answer them). Keep the user's own filters and period unless the follow-up is about something else.
- Never repeat the first query, never ask about data that does not exist, never ask the user.
- If the first result already answers the question well, return no follow-ups.
- reason: one sentence on why (or why not)."""


class FollowUp(BaseModel):
    question: str = Field(description="One plain-English question the data can answer")
    purpose: str = Field(description="What it adds, in a few words, e.g. 'shows mix, not just size'")


class AnalystDecision(BaseModel):
    follow_ups: list[FollowUp] = Field(default_factory=list)
    reason: str


def analysis_triggers(parts, route: str, layer: SemanticLayer, distinct: dict[str, int]) -> list[str]:
    """Plain-code reasons a question may need more than one view. parts: objects with .query and
    .result (the main results). distinct: number of values per dimension, from the value index."""
    triggers: list[str] = []
    if route == "decompose":
        triggers.append("the question has several parts")
    for p in parts:
        q, r = p.query, p.result
        if q is None:
            continue
        many = [d for d in q.dimensions if distinct.get(d, 0) > BIG_GROUP]
        raw = [m for m in q.metrics if layer.metric(m).type == "simple"]
        if many and raw and not (q.time and q.time.compare_to):
            triggers.append(f"ranking of many {many[0]} groups ({distinct[many[0]]}) by raw volume "
                            f"({', '.join(raw)}): group size may drive the ranking")
        if len(r.rows) > LARGE_RESULT:
            triggers.append(f"large result ({len(r.rows)} rows): a compact rate or share view may answer better")
    return list(dict.fromkeys(triggers))


HINTS = [  # trigger prefix -> plain-language reason shown to the user (no model involved)
    ("ranking of many", "the ranking covers many {group}, so size can drive it"),
    ("large result", "the result is large, and a compact rate or share view may read better"),
    ("the question has several parts", "the question has several parts"),
]
SUGGESTION = ("Analyst mode could add context here: {reasons}. It adds up to {n} supporting views such as "
              "shares or mix (a few seconds slower).")


def suggestion_text(triggers: list[str]) -> str | None:
    """The one-line offer shown when code triggers fired but analyst mode is off. Plain code."""
    def plural(dimension: str) -> str:  # territory_name -> territories, rep_name -> reps, hcp_id -> hcp ids
        word = dimension.removesuffix("_name").replace("_", " ")
        return word[:-1] + "ies" if word.endswith("y") else word + "s"

    reasons = []
    for t in triggers:
        for prefix, hint in HINTS:
            if t.startswith(prefix):
                group = plural(t.split("many ", 1)[1].split(" groups", 1)[0]) if prefix == "ranking of many" else ""
                reasons.append(hint.format(group=group))
    reasons = list(dict.fromkeys(reasons))
    return SUGGESTION.format(reasons="; ".join(reasons), n=MAX_FOLLOW_UPS) if reasons else None


def describe_catalogue(layer: SemanticLayer) -> str:
    metrics = ", ".join(f"{m.name} ({m.label or m.name})" for m in layer.metrics)
    dims = ", ".join(d.name for d in layer.dimensions)
    return f"Metrics: {metrics}\nDimensions: {dims}\nAlso available: formulary status (tier, prior authorisation) by plan and product."


class Analyst:
    def __init__(self, model, layer: SemanticLayer):
        self.model = model.with_structured_output(AnalystDecision, method="json_schema")
        self.system = SystemMessage(content=[{
            "type": "text",
            "text": INSTRUCTIONS.format(max_n=MAX_FOLLOW_UPS) + "\n\n## Catalogue\n" + describe_catalogue(layer),
            "cache_control": {"type": "ephemeral"},
        }])

    def review(self, question: str, first_results: str, triggers: list[str]) -> AnalystDecision:
        prompt = (f"Question: {question}\n\nWhy this was flagged for review:\n- " + "\n- ".join(triggers)
                  + f"\n\nFirst result(s):\n{first_results}")
        decision: AnalystDecision = self.model.invoke([self.system, HumanMessage(prompt)])
        decision.follow_ups = decision.follow_ups[:MAX_FOLLOW_UPS]  # enforced in code, not trusted to the model
        return decision
