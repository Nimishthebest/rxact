"""Ask the diabetes dataset a question from the terminal.

    python scripts/ask.py "What was Glucavex market share by region in Q2 2026?"
    python scripts/ask.py                     # interactive: type questions, empty line to quit
    python scripts/ask.py --show-sql "..."    # also print the SemanticQuery and SQL
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def show(answer, show_sql: bool) -> None:
    print(f"\n{answer.text}\n")
    print(f"[route: {answer.route}]")
    if show_sql:
        for k, part in enumerate(answer.parts, 1):
            print(f"\n--- Part {k} ({part.source}): {part.question}")
            if part.query is not None:
                print(part.query.model_dump_json(exclude_defaults=True, indent=2))
            for a in part.assumptions:
                print(f"assumption: {a}")
            print(part.sql)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("question", nargs="?")
    parser.add_argument("--show-sql", action="store_true")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to cp1252 and garble dashes

    from dotenv import load_dotenv

    from pharmasql.assistant import Assistant
    from pharmasql.config import chat_model

    load_dotenv(ROOT / ".env")
    data_dir = ROOT / "data" / "sample" / "diabetes"
    if not data_dir.exists():
        raise SystemExit(f"{data_dir} not found: run scripts/generate_synthetic_data.py first")
    assistant = Assistant.from_files(sorted(data_dir.iterdir()), ROOT / "semantic_layers" / "diabetes.yaml",
                                     chat_model("semantic_query"), chat_model("answer"),
                                     fallback_model=chat_model("sql_fallback"))

    if args.question:
        show(assistant.ask(args.question), args.show_sql)
        return
    while (question := input("question> ").strip()):
        show(assistant.ask(question), args.show_sql)


if __name__ == "__main__":
    main()
