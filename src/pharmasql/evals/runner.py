"""Score a text-to-SQL system on a golden set and log the run to MLflow.

What goes in:   golden YAML, a loaded DuckDB connection, and a "system": any function
                question -> SQL (the naive baseline today; System A / B later)
What comes out: one ItemResult per question, a summary dict of scores, an MLflow run
Who calls it:   scripts/run_eval.py

Scores
- execution_accuracy        share of items WITH gold SQL whose result matches (see compare.py)
- execution_accuracy_<path> the same, split by expected_path (semantic / fallback / clarify / ...)
- error_rate                share whose SQL failed to run or was not a read-only query
- routing_accuracy          (systems that report a route) share whose route matches expected_path;
  routing_accuracy_<path>   also split by expected_path. The "unsupported" route counts as "fallback".
- answer_quality            (systems that return answer text, with a judge) mean share of key_facts
  answer_quality_<path>     the judge marks as met; also split by expected_path. See judge.py.
Items without gold SQL (refuse) are listed but not scored for SQL; routing and answers still are.
Items with a history (follow-ups like "What about Q1?") are asked with those earlier turns; the judge sees
the item's standalone question, written by hand, never the system's own rewriting of it.
For clarify items with gold SQL, asking back is the right answer and counts as a match; so does answering
the primary reading. For decompose items the gold SQL is the *primary reading*, so a miss there is softer:
answer_quality is the better measure for them.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import duckdb
import yaml
from pydantic import BaseModel

from pharmasql.llm.rewrite import Turn

from .compare import Comparison, evaluate_sql
from .judge import AnswerJudge, Judgement

ROUTE_TO_PATH = {"semantic": "semantic", "decompose": "decompose", "clarify": "clarify",
                 "refuse": "refuse", "unsupported": "fallback", "fallback": "fallback", "failed": "failed"}


class SystemOutput(BaseModel):
    """What a system may return instead of a bare SQL string: the SQL, the route it chose, and
    (for systems that answer) the final answer text the judge grades."""

    sql: str | None = None
    route: str | None = None
    answer: str | None = None
    notes: str | None = None    # anything worth logging per question, e.g. what the analyst did


# question -> output; follow-up items also pass history=[Turn, ...]
System = Callable[..., "str | None | SystemOutput"]


class GoldenItem(BaseModel):
    id: str
    question: str
    category: str
    expected_path: str
    gold_sql: str | None = None
    key_facts: list[str] = []
    notes: str | None = None
    author: str = ""
    history: list[Turn] = []        # follow-ups: the earlier turns of the chat, fixed text
    standalone: str | None = None   # follow-ups: the complete question it should be understood as


class ItemResult(BaseModel):
    id: str
    question: str
    category: str
    expected_path: str
    sql: str | None
    comparison: Comparison
    seconds: float
    generation_error: str | None = None
    route: str | None = None
    answer: str | None = None
    notes: str | None = None
    judgement: Judgement | None = None
    judge_error: str | None = None

    @property
    def route_ok(self) -> bool | None:
        return None if self.route is None else ROUTE_TO_PATH.get(self.route) == self.expected_path

    def row(self) -> dict:
        """Flat dict for the MLflow results table / a DataFrame."""
        j = self.judgement
        return {
            "id": self.id, "expected_path": self.expected_path, "route": self.route or "",
            "category": self.category, "status": self.comparison.status, "reason": self.comparison.reason,
            "gold_shape": str(self.comparison.gold_shape), "pred_shape": str(self.comparison.pred_shape),
            "seconds": round(self.seconds, 2), "question": self.question, "sql": self.sql or "",
            "generation_error": self.generation_error or "", "answer": self.answer or "",
            "notes": self.notes or "",
            "answer_score": "" if j is None else round(j.score, 3),
            "facts_missed": "" if j is None else " | ".join(j.missed()),
            "judge_reasons": "" if j is None else " | ".join(f"{'OK' if v.met else 'MISS'}: {v.reason}"
                                                             for v in j.verdicts),
            "judge_error": self.judge_error or "",
        }


def load_golden(path: str | Path) -> tuple[dict, list[GoldenItem]]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return data, [GoldenItem.model_validate(q) for q in data["questions"]]


def score(item: GoldenItem, sql: str | None, route: str | None, con: duckdb.DuckDBPyConnection,
          timeout_s: float = 30.0) -> Comparison:
    """The same rules for every system: asking back is right where the item says so, otherwise the numbers decide."""
    if item.gold_sql and item.expected_path == "clarify" and route == "clarify" and not sql:
        return Comparison(status="match", reason="asked back, as it should")
    return evaluate_sql(con, sql, item.gold_sql, timeout_s)


def run_eval(system: System, items: list[GoldenItem], con: duckdb.DuckDBPyConnection,
             workers: int = 4, timeout_s: float = 30.0, judge: AnswerJudge | None = None) -> list[ItemResult]:
    """Generate SQL for every item (in parallel: it's LLM-bound), then execute one by one
    (a DuckDB connection is not shared across threads), then, if a judge is given, grade every
    answer against its key_facts (in parallel again)."""

    def generate(item: GoldenItem) -> tuple[SystemOutput, str | None, float]:
        start = time.perf_counter()
        try:
            out = system(item.question, history=item.history) if item.history else system(item.question)
            out = out if isinstance(out, SystemOutput) else SystemOutput(sql=out)
            return out, None, time.perf_counter() - start
        except Exception as e:  # noqa: BLE001 - an API failure is a result, not a crash
            return SystemOutput(), f"{type(e).__name__}: {e}", time.perf_counter() - start

    with ThreadPoolExecutor(max_workers=workers) as pool:
        generated = list(pool.map(generate, items))

    results = []
    for item, (out, gen_error, seconds) in zip(items, generated):
        comparison = score(item, out.sql, out.route, con, timeout_s)
        results.append(ItemResult(
            id=item.id, question=item.question, category=item.category,
            expected_path=item.expected_path, sql=out.sql, comparison=comparison,
            seconds=seconds, generation_error=gen_error, route=out.route, answer=out.answer,
            notes=out.notes,
        ))

    if judge is not None:
        by_id = {i.id: i for i in items}

        def grade(r: ItemResult) -> None:
            item = by_id[r.id]
            if not r.answer or not item.key_facts:
                return
            try:
                r.judgement = judge.judge(item.standalone or item.question, r.answer, item.key_facts, item.notes)
            except Exception as e:  # noqa: BLE001 - a judge failure is recorded, not fatal
                r.judge_error = f"{type(e).__name__}: {e}"

        with ThreadPoolExecutor(max_workers=workers) as pool:
            list(pool.map(grade, results))
    return results


def summarise(results: list[ItemResult]) -> dict[str, float]:
    scored = [r for r in results if r.comparison.status != "not_scored"]
    if not scored:
        return {}

    def accuracy(rs: list[ItemResult]) -> float:
        return sum(r.comparison.status == "match" for r in rs) / len(rs)

    summary = {
        "execution_accuracy": accuracy(scored),
        "error_rate": sum(r.comparison.status in ("error", "invalid", "no_sql") for r in scored) / len(scored),
        "n_scored": len(scored),
        "mean_seconds": sum(r.seconds for r in results) / len(results),
    }
    for path in sorted({r.expected_path for r in scored}):
        summary[f"execution_accuracy_{path}"] = accuracy([r for r in scored if r.expected_path == path])

    routed = [r for r in results if r.route is not None]
    if routed:
        summary["routing_accuracy"] = sum(r.route_ok for r in routed) / len(routed)
        for path in sorted({r.expected_path for r in routed}):
            rs = [r for r in routed if r.expected_path == path]
            summary[f"routing_accuracy_{path}"] = sum(r.route_ok for r in rs) / len(rs)

    judged = [r for r in results if r.judgement is not None]
    if judged:
        summary["answer_quality"] = sum(r.judgement.score for r in judged) / len(judged)
        summary["answers_fully_correct"] = sum(r.judgement.score == 1.0 for r in judged) / len(judged)
        summary["n_judged"] = len(judged)
        for path in sorted({r.expected_path for r in judged}):
            rs = [r for r in judged if r.expected_path == path]
            summary[f"answer_quality_{path}"] = sum(r.judgement.score for r in rs) / len(rs)
    return summary


def log_to_mlflow(results: list[ItemResult], summary: dict, params: dict) -> None:
    """Log params, scores and the per-question table to the ACTIVE MLflow run. The caller opens
    the run before generating SQL, so the LLM traces from autolog land in the same run."""
    import mlflow  # optional dependency ([llm] extra); imported here so the rest works without it

    mlflow.set_tag("eval", "golden")
    mlflow.log_params(params)
    mlflow.log_metrics(summary)
    mlflow.log_table({k: [r.row()[k] for r in results] for k in results[0].row()}, "results.json")


def format_report(results: list[ItemResult], summary: dict) -> str:
    lines = [f"{'id':<5} {'path':<10} {'route':<12} {'status':<11} {'answer':<7} reason / facts missed"]
    for r in results:
        route = "" if r.route is None else r.route + ("" if r.route_ok else " (X)")
        score = "" if r.judgement is None else f"{r.judgement.score:.2f}"
        note = r.generation_error or r.judge_error or (
            "missed: " + "; ".join(r.judgement.missed()) if r.judgement and r.judgement.missed()
            else r.comparison.reason)
        lines.append(f"{r.id:<5} {r.expected_path:<10} {route:<12} {r.comparison.status:<11} {score:<7} {note[:90]}")
    lines.append("")
    for k, v in summary.items():
        lines.append(f"{k:<36} {v:.3f}" if isinstance(v, float) else f"{k:<36} {v}")
    return "\n".join(lines)
