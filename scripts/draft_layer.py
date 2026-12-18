"""Draft a semantic layer for a dataset with the copilot, for a person to review.

    python scripts/draft_layer.py --dataset immunology
    python scripts/draft_layer.py --dataset immunology --context "Our brand is Dermavio."
    python scripts/draft_layer.py --dataset immunology --compare semantic_layers/immunology.yaml
    python scripts/draft_layer.py --files path/to/a.xlsx path/to/b.csv --name oncology

Writes semantic_layers/drafts/<name>.yaml (never the approved semantic_layers/<name>.yaml): the draft
YAML under a header listing the open questions, what was left out, and the checks against the data.
--compare scores the draft against a reviewed layer (same totals / same groupings, names ignored).
To score a draft on a golden set: python scripts/run_eval.py --golden ... --layer <draft>
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dataset", help="folder in data/sample")
    parser.add_argument("--files", nargs="+", help="Excel / CSV files instead of a data/sample folder")
    parser.add_argument("--name", help="dataset name for the draft file (default: --dataset)")
    parser.add_argument("--context", default="", help="notes for the copilot, e.g. which brand is ours")
    parser.add_argument("--model", default="copilot", help="job name from config/models.yaml, or a model id")
    parser.add_argument("--out", help="output path (default semantic_layers/drafts/<name>.yaml)")
    parser.add_argument("--compare", help="a reviewed layer to compare the draft against")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if not (args.dataset or args.files):
        parser.error("give --dataset or --files")
    name = args.name or args.dataset or Path(args.files[0]).stem

    from dotenv import load_dotenv

    from pharmasql.config import chat_model, model_name
    from pharmasql.guardrails import harden_connection
    from pharmasql.ingest import connect, load_files
    from pharmasql.ingest.profiler import profile_dataset
    from pharmasql.llm.copilot import Copilot, render_draft

    load_dotenv(ROOT / ".env")
    files = [Path(f) for f in args.files] if args.files else sorted((ROOT / "data" / "sample" / args.dataset).iterdir())
    con = connect()
    report = load_files(files, con)
    profile = profile_dataset(con, report.table_names())
    harden_connection(con)  # the draft's expressions are model-written SQL

    print(f"Loaded {len(report.tables)} tables; drafting with {model_name(args.model)} ...")
    res = Copilot(chat_model(args.model, max_tokens=32_000)).draft(con, profile, report, args.context)

    out = Path(args.out) if args.out else ROOT / "semantic_layers" / "drafts" / f"{name}.yaml"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_draft(res, name, model_name(args.model), dt.date.today().isoformat()), encoding="utf-8")

    print(f"Draft: {out}  ({res.status}, {res.attempts} attempt(s))")
    for k, problems in enumerate(res.history, 1):
        print(f"  attempt {k}: {len(problems)} problem(s)" + "".join(f"\n    - {p}" for p in problems[:8]))
    if res.layer:
        print(f"  {len(res.layer.tables)} tables, {len(res.layer.joins)} joins, {len(res.layer.dimensions)} dimensions, "
              f"{len(res.layer.metrics)} metrics")
    for w in res.warnings:
        print(f"  warning: {w}")
    print("\nOpen questions for you:")
    for k, q in enumerate(res.open_questions, 1):
        print(f"  {k}. [{q.topic}] {q.question}\n     assumed: {q.assumed}")
    print("\nLeft out:" + "".join(f"\n  - {x}" for x in res.left_out or ["(nothing)"]))

    if args.compare and res.layer:
        from pharmasql.evals.layer_compare import compare_layers, metric_totals
        from pharmasql.semantic import load_layer

        comparison = compare_layers(con, load_layer(args.compare), res.layer)
        print(f"\nCompared with {args.compare}:\n" + comparison.report(metric_totals(con, res.layer)))


if __name__ == "__main__":
    main()
