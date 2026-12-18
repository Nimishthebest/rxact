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
Items without gold SQL (refuse) are listed but not scored for SQL; routing still scores them.
For clarify / decompose items the gold SQL is the *primary reading*, so a miss there is softer.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import duckdb
import yaml
from pydantic import BaseModel

from .compare import Comparison, evaluate_sql

ROUTE_TO_PATH = {"semantic": "semantic", "decompose": "decompose", "clarify": "clarify",
                 "refuse": "refuse", "unsupported": "fallback", "fallback": "fallback", "failed": "failed"}


class SystemOutput(BaseModel):
    """What a system may return instead of a bare SQL string: the SQL plus the route it chose."""

    sql: str | None = None
    route: str | None = None


System = Callable[[str], "str | None | SystemOutput"]


class GoldenItem(BaseModel):
    id: str
    question: str
    category: str
    expected_path: str
    gold_sql: str | None = None
    author: str = ""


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

    @property
    def route_ok(self) -> bool | None:
        return None if self.route is None else ROUTE_TO_PATH.get(self.route) == self.expected_path

    def row(self) -> dict:
        """Flat dict for the MLflow results table / a DataFrame."""
        return {
            "id": self.id, "expected_path": self.expected_path, "route": self.route or "",
            "category": self.category, "status": self.comparison.status, "reason": self.comparison.reason,
            "gold_shape": str(self.comparison.gold_shape), "pred_shape": str(self.comparison.pred_shape),
            "seconds": round(self.seconds, 2), "question": self.question, "sql": self.sql or "",
            "generation_error": self.generation_error or "",
        }


def load_golden(path: str | Path) -> tuple[dict, list[GoldenItem]]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return data, [GoldenItem.model_validate(q) for q in data["questions"]]


def run_eval(system: System, items: list[GoldenItem], con: duckdb.DuckDBPyConnection,
             workers: int = 4, timeout_s: float = 30.0) -> list[ItemResult]:
    """Generate SQL for every item (in parallel: it's LLM-bound), then execute one by one
    (a DuckDB connection is not shared across threads)."""

    def generate(item: GoldenItem) -> tuple[SystemOutput, str | None, float]:
        start = time.perf_counter()
        try:
            out = system(item.question)
            out = out if isinstance(out, SystemOutput) else SystemOutput(sql=out)
            return out, None, time.perf_counter() - start
        except Exception as e:  # noqa: BLE001 - an API failure is a result, not a crash
            return SystemOutput(), f"{type(e).__name__}: {e}", time.perf_counter() - start

    with ThreadPoolExecutor(max_workers=workers) as pool:
        generated = list(pool.map(generate, items))

    results = []
    for item, (out, gen_error, seconds) in zip(items, generated):
        comparison = evaluate_sql(con, out.sql, item.gold_sql, timeout_s)
        results.append(ItemResult(
            id=item.id, question=item.question, category=item.category,
            expected_path=item.expected_path, sql=out.sql, comparison=comparison,
            seconds=seconds, generation_error=gen_error, route=out.route,
        ))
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
    lines = [f"{'id':<5} {'path':<10} {'route':<12} {'status':<11} reason"]
    for r in results:
        reason = r.generation_error or r.comparison.reason
        route = "" if r.route is None else r.route + ("" if r.route_ok else " (X)")
        lines.append(f"{r.id:<5} {r.expected_path:<10} {route:<12} {r.comparison.status:<11} {reason[:80]}")
    lines.append("")
    for k, v in summary.items():
        lines.append(f"{k:<36} {v:.3f}" if isinstance(v, float) else f"{k:<36} {v}")
    return "\n".join(lines)
