"""Ask a dataset a question from the terminal (diabetes by default).

    python scripts/ask.py "What was Glucavex market share by region in Q2 2026?"
    python scripts/ask.py                     # interactive chat: follow-ups work ("What about Q1?");
                                              # "new" starts a new chat, empty line quits
    python scripts/ask.py --show-sql "..."    # also print the SemanticQuery and SQL of every part
    python scripts/ask.py --analyst "..."     # analyst mode on for every question
    python scripts/ask.py --dataset immunology "..."   # any dataset with data/sample/<name> + semantic_layers/<name>.yaml

Analyst mode is off by default. When a question looks like it would benefit (decided by code, not
a model), the answer ends with a short suggestion; interactively you can rerun it with analyst mode.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def show(answer, show_sql: bool) -> None:
    if answer.understood_as:
        print(f"\nUnderstood as: {answer.understood_as}")
    print(f"\n{answer.text}\n")
    print(f"[route: {answer.route}]  [{answer.analysis.describe()}]")
    if show_sql:
        for k, part in enumerate(answer.parts, 1):
            label = part.source if part.role == "main" else f"{part.source}, supporting: {part.purpose}"
            print(f"\n--- Part {k} ({label}): {part.question}")
            if part.query is not None:
                print(part.query.model_dump_json(exclude_defaults=True, indent=2))
            for a in part.assumptions:
                print(f"assumption: {a}")
            print(part.sql)
    if answer.suggestion:
        print(f"\n{answer.suggestion}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("question", nargs="?")
    parser.add_argument("--show-sql", action="store_true")
    parser.add_argument("--analyst", action="store_true", help="analyst mode on for every question")
    parser.add_argument("--dataset", default="diabetes", help="folder in data/sample with a matching semantic layer")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to cp1252 and garble dashes

    from dotenv import load_dotenv

    from pharmasql.assistant import Assistant
    from pharmasql.config import chat_model
    from pharmasql.llm.rewrite import Turn

    load_dotenv(ROOT / ".env")
    data_dir = ROOT / "data" / "sample" / args.dataset
    if not data_dir.exists():
        raise SystemExit(f"{data_dir} not found: run scripts/generate_synthetic_data.py first")
    assistant = Assistant.from_files(sorted(data_dir.iterdir()), ROOT / "semantic_layers" / f"{args.dataset}.yaml",
                                     chat_model("semantic_query"), chat_model("answer"),
                                     fallback_model=chat_model("sql_fallback"), analyst_model=chat_model("analyst"),
                                     rewrite_model=chat_model("rewrite"))

    if args.question:
        answer = assistant.ask(args.question, analyst=args.analyst)
        show(answer, args.show_sql)
        if answer.suggestion:
            print('(To include it: python scripts/ask.py --analyst "your question")')
        return
    history: list[Turn] = []
    while (question := input("question> ").strip()):
        if question.lower() == "new":
            history = []
            print("(new chat)")
            continue
        answer = assistant.ask(question, analyst=args.analyst, history=history)
        show(answer, args.show_sql)
        if answer.suggestion and input("Run again with analyst mode? [y/N] ").strip().lower() == "y":
            answer = assistant.ask(question, analyst=True, history=history)
            show(answer, args.show_sql)
        history.append(Turn(question=question, understood_as=answer.understood_as, answer=answer.text))


if __name__ == "__main__":
    main()
