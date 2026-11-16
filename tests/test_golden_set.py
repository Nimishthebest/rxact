"""The golden set itself must be correct: every gold SQL runs and returns rows, every gold
SemanticQuery is valid against the semantic layer, and the facts we quote match the data."""

from pathlib import Path

import pytest
import yaml

from pharmasql.semantic import SemanticQuery, load_layer

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = yaml.safe_load((ROOT / "evals" / "golden" / "diabetes.yaml").read_text(encoding="utf-8"))
ITEMS = GOLDEN["questions"]
PATHS = {"semantic", "fallback", "decompose", "clarify", "refuse"}


@pytest.fixture(scope="module")
def layer():
    return load_layer(ROOT / GOLDEN["layer"])


def test_ids_are_unique_and_fields_present():
    ids = [q["id"] for q in ITEMS]
    assert len(ids) == len(set(ids))
    for q in ITEMS:
        assert q["expected_path"] in PATHS, q["id"]
        assert q["question"] and q["key_facts"], q["id"]
        if q["expected_path"] == "semantic":
            assert "semantic_query" in q, f"{q['id']}: semantic items need a gold semantic_query"


@pytest.mark.parametrize("item", [q for q in ITEMS if "gold_sql" in q], ids=lambda q: q["id"])
def test_gold_sql_runs_and_returns_rows(item, diabetes):
    con, _ = diabetes
    rows = con.execute(item["gold_sql"]).fetchall()
    assert rows, f"{item['id']}: gold SQL returned no rows"
    assert rows[0][0] is not None, f"{item['id']}: gold SQL returned NULL"


@pytest.mark.parametrize("item", [q for q in ITEMS if "semantic_query" in q], ids=lambda q: q["id"])
def test_gold_semantic_query_is_valid(item, layer):
    q = SemanticQuery.model_validate(item["semantic_query"])
    assert q.validate_against(layer) == [], item["id"]


def test_quoted_facts_match_the_data(diabetes):
    con, _ = diabetes
    run = lambda sql: con.execute(sql).fetchall()  # noqa: E731
    by_id = {q["id"]: q for q in ITEMS}
    assert run(by_id["H01"]["gold_sql"])[0][0] == 4330
    assert run(by_id["H04"]["gold_sql"])[0][0] == "Northeast - NY"
    assert run(by_id["H06"]["gold_sql"]) == [("Summitline PPO", "Sitrova", "Non-Preferred", "N")]
    assert run(by_id["S08"]["gold_sql"])[0][0] == "Northeast"
    assert run(by_id["H08"]["gold_sql"])[0][0] == "Commercial"
