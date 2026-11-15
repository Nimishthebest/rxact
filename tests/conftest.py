"""Shared fixtures: generate the synthetic datasets once (if missing) and load them into DuckDB."""

import subprocess
import sys
from pathlib import Path

import pytest

from pharmasql.ingest import connect, load_files

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "data" / "sample"


def _ensure_data() -> None:
    if not (SAMPLE / "diabetes" / "pharma_commercial.xlsx").exists() or \
       not (SAMPLE / "immunology" / "rx_monthly_immunology.xlsx").exists():
        subprocess.run([sys.executable, str(ROOT / "scripts" / "generate_synthetic_data.py"),
                        "--out", str(SAMPLE)], check=True, cwd=ROOT)


def _load(dataset: str):
    _ensure_data()
    con = connect()
    report = load_files(sorted((SAMPLE / dataset).iterdir()), con)
    return con, report


@pytest.fixture(scope="session")
def diabetes():
    return _load("diabetes")


@pytest.fixture(scope="session")
def immunology():
    return _load("immunology")
