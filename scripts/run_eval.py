"""Score a system on the golden set and log the run to MLflow.

    python scripts/run_eval.py --system baseline                   # model from config (sql_fallback job)
    python scripts/run_eval.py --system baseline --model answer    # a job name or a model id
    python scripts/run_eval.py --system baseline --only S01,S02,H05
    python scripts/run_eval.py --system semantic                   # LLM -> SemanticQuery -> compiler
    python scripts/run_eval.py --system full                       # router + SQL fallback (Sonnet)
    python scripts/run_eval.py --system assistant                  # whole pipeline + answers graded by the judge
    python scripts/run_eval.py --system gold                       # sanity check: gold vs itself = 1.0, no LLM
    python scripts/run_eval.py --system assistant --golden evals/golden/immunology.yaml   # another dataset
    python scripts/run_eval.py --system assistant --golden evals/golden/immunology.yaml \
        --layer semantic_layers/drafts/immunology.yaml                                   # score a copilot draft

    python scripts/run_eval.py --system assistant --golden evals/golden/diabetes_followups.yaml   # chat follow-ups

Then `mlflow ui` and open the "pharma-semantic-sql" experiment to compare runs.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def build_system(name: str, model_job: str, con, items, votes: int = 3, analyst: bool = False,
                 layer_path: Path | None = None):
    """layer_path: the dataset's semantic layer (run_eval passes the golden file's 'layer')."""
    if name == "gold":
        by_question = {i.question: i.gold_sql for i in items}
        return by_question.get, "none"

    if name == "baseline":
        from pharmasql.baseline.naive import describe_schema, generate_sql
        from pharmasql.config import chat_model, model_name

        schema = describe_schema(con)
        model = chat_model(model_job)
        _check_model(model, model_name(model_job))
        return (lambda question: generate_sql(question, schema, model)), model_name(model_job)

    if name == "semantic":
        from pharmasql.config import chat_model, model_name
        from pharmasql.llm import SemanticQueryGenerator, VotingPlanner, describe_data_range
        from pharmasql.semantic import build_value_index, load_layer

        layer = load_layer(layer_path)
        index = build_value_index(con, layer)
        model = chat_model(model_job)
        _check_model(model, model_name(model_job))
        from pharmasql.evals import SystemOutput

        planner = VotingPlanner(SemanticQueryGenerator(layer, index, model, describe_data_range(con, layer)), votes)

        def system(question: str) -> SystemOutput:
            # SQL is scored only for single-part answers; every route is scored for routing accuracy
            plan = planner.plan(question)
            return SystemOutput(sql=plan.parts[0].sql if plan.route == "semantic" else None, route=plan.route)
        return system, model_name(model_job)

    if name == "full":
        # the router + the SQL fallback (Sonnet) for "unsupported" / "failed" routes
        from pharmasql.config import chat_model, model_name
        from pharmasql.evals import SystemOutput
        from pharmasql.llm import SemanticQueryGenerator, VotingPlanner, describe_data_range
        from pharmasql.llm.fallback import FallbackSQLWriter
        from pharmasql.semantic import build_value_index, load_layer

        layer = load_layer(layer_path)
        data_range = describe_data_range(con, layer)
        query_model, fallback_model = chat_model(model_job), chat_model("sql_fallback")
        _check_model(query_model, model_name(model_job))
        _check_model(fallback_model, model_name("sql_fallback"))
        planner = VotingPlanner(SemanticQueryGenerator(layer, build_value_index(con, layer), query_model, data_range),
                                votes)
        fallback = FallbackSQLWriter(con, layer, fallback_model, data_range)

        def system(question: str) -> SystemOutput:
            plan = planner.plan(question)
            if plan.route in ("unsupported", "failed"):
                res = fallback.answer(question)
                return SystemOutput(sql=res.sql if res.status == "answered" else None, route="fallback")
            return SystemOutput(sql=plan.parts[0].sql if plan.route == "semantic" else None, route=plan.route)
        return system, f"{model_name(model_job)}+{model_name('sql_fallback')}"

    if name == "assistant":
        # the whole pipeline, as users get it: route -> SQL -> answer text (graded by the judge)
        from pharmasql.assistant import Assistant
        from pharmasql.config import chat_model, model_name
        from pharmasql.evals import SystemOutput
        from pharmasql.semantic import load_layer

        models = {job: chat_model(job) for job in ("answer", "sql_fallback", "analyst", "rewrite")}
        models["query"] = chat_model(model_job)
        for job, m in models.items():
            _check_model(m, model_name(model_job if job == "query" else job))
        assistant = Assistant(con, load_layer(layer_path), models["query"],
                              models["answer"], fallback_model=models["sql_fallback"], votes=votes,
                              analyst_model=models.get("analyst"), rewrite_model=models["rewrite"])

        def system(question: str, history=()) -> SystemOutput:
            # analyst off: suggestions are still recorded in notes
            ans = assistant.ask(question, analyst=analyst, history=list(history))
            # the main part's SQL is scored; supporting parts from the analyst are not
            sql = next((p.sql for p in ans.parts if p.role == "main"), None) \
                if sum(p.role == "main" for p in ans.parts) == 1 else None
            notes = ans.analysis.describe() + (f" | understood as: {ans.understood_as}" if history else "")
            return SystemOutput(sql=sql, route=ans.route, answer=ans.text, notes=notes)
        return system, f"{model_name(model_job)}+{model_name('answer')}+{model_name('sql_fallback')}"

    raise SystemExit(f"unknown system '{name}' (choose: baseline, semantic, full, assistant, gold)")


def _check_model(model, name: str) -> None:
    try:  # fail fast on a bad API key / model id instead of logging N identical failures
        model.invoke("Reply with OK.")
    except Exception as e:  # noqa: BLE001
        raise SystemExit(f"model check failed for {name}: {type(e).__name__}: {e}")


def git_commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                              capture_output=True, text=True, check=True).stdout.strip()
    except Exception:  # noqa: BLE001
        return "unknown"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--system", default="baseline")
    parser.add_argument("--model", help="job name from config/models.yaml, or a model id "
                                        "(default: sql_fallback for baseline, semantic_query for semantic)")
    parser.add_argument("--golden", default=str(ROOT / "evals" / "golden" / "diabetes.yaml"))
    parser.add_argument("--only", help="comma-separated item ids")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--votes", type=int, default=3, help="plans per question; the majority route wins")
    parser.add_argument("--analyst", action="store_true", help="assistant system: analyst mode on for every question")
    parser.add_argument("--no-mlflow", action="store_true", help="print the report only")
    parser.add_argument("--judge", default="judge", help="job or model id grading answers (assistant system)")
    parser.add_argument("--no-judge", action="store_true", help="skip grading answers")
    parser.add_argument("--layer", help="semantic layer to use instead of the golden file's (e.g. a copilot draft)")
    args = parser.parse_args()

    from dotenv import load_dotenv

    from pharmasql.evals import format_report, load_golden, log_to_mlflow, run_eval, summarise
    from pharmasql.ingest import connect, load_files

    load_dotenv(ROOT / ".env")
    golden, items = load_golden(args.golden)
    if args.only:
        wanted = set(args.only.split(","))
        items = [i for i in items if i.id in wanted]

    data_dir = ROOT / "data" / "sample" / golden["dataset"]
    if not data_dir.exists():
        sys.exit(f"{data_dir} not found: run scripts/generate_synthetic_data.py first")
    con = connect()
    load_files(sorted(data_dir.iterdir()), con)
    from pharmasql.guardrails import harden_connection

    harden_connection(con)  # every system's SQL (baseline and fallback are LLM-written) runs locked down

    default_job = {"baseline": "sql_fallback", "semantic": "semantic_query",
                   "full": "semantic_query", "assistant": "semantic_query"}.get(args.system, "none")
    system, model = build_system(args.system, args.model or default_job, con, items, args.votes, args.analyst,
                                 Path(args.layer) if args.layer else ROOT / golden["layer"])

    judge, judge_name = None, "none"
    if args.system == "assistant" and not args.no_judge:  # only this system returns answer text
        from pharmasql.config import chat_model, model_name
        from pharmasql.evals import AnswerJudge

        judge_model = chat_model(args.judge)
        _check_model(judge_model, model_name(args.judge))
        judge, judge_name = AnswerJudge(judge_model), model_name(args.judge)

    if args.no_mlflow:
        results = run_eval(system, items, con, workers=args.workers, judge=judge)
        print(format_report(results, summarise(results)))
        return

    import mlflow

    mlflow.set_experiment("pharma-semantic-sql")
    mlflow.langchain.autolog()  # each LLM call becomes a trace linked to the active run
    with mlflow.start_run(run_name=f"{args.system}-{model}") as run:
        results = run_eval(system, items, con, workers=args.workers, judge=judge)
        summary = summarise(results)
        params = {"system": args.system, "model": model, "votes": args.votes, "judge": judge_name,
                  "analyst": args.system == "assistant" and args.analyst, "dataset": golden["dataset"],
                  "golden": Path(args.golden).name, "n_items": len(items), "git_commit": git_commit(),
                  "layer": Path(args.layer).name if args.layer else Path(golden["layer"]).name}
        log_to_mlflow(results, summary, params)
    print(format_report(results, summary))
    print(f"\nMLflow run {run.info.run_id}")


if __name__ == "__main__":
    main()
