"""Generate the synthetic pharma datasets (DEV-TIME TOOL, not part of the app).

The app never imports this. It exists because we can't use real client data:
these files stand in for what a commercial-ops analyst would upload, and the
golden eval questions are written against them.

Datasets (both fictional, deterministic seeds, data ends June 2026):
  diabetes    -> data/sample/diabetes/pharma_commercial.xlsx        one workbook, 5 sheets, weekly
  immunology  -> data/sample/immunology/*.xlsx + *.csv              5 files, monthly, messy naming

Usage:
  python scripts/generate_synthetic_data.py                 # both
  python scripts/generate_synthetic_data.py --dataset immunology
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))  # make `synthdata` importable when run as a script

from synthdata import diabetes, immunology  # noqa: E402

DATASETS = {"diabetes": diabetes, "immunology": immunology}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dataset", choices=[*DATASETS, "all"], default="all")
    ap.add_argument("--out", type=Path, default=Path("data/sample"))
    args = ap.parse_args()

    names = list(DATASETS) if args.dataset == "all" else [args.dataset]
    for name in names:
        print(f"\n[{name}]")
        DATASETS[name].export(args.out / name)
    print("\nDone.")


if __name__ == "__main__":
    main()
