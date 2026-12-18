"""A second, differently shaped dataset through the SAME code: the immunology layer must match the
data, the compiler must reproduce every hand-written gold answer, and the quirks this dataset adds
(codes, Planned calls, timestamps, 2099 end dates) must be handled."""

from pathlib import Path

import pytest
import yaml

from pharmasql.compiler import compile_query
from pharmasql.evals import evaluate_sql
from pharmasql.ingest import connect, load_files
from pharmasql.llm.semantic_query import build_system_prompt, describe_data_range
from pharmasql.semantic import SemanticQuery, build_value_index, load_layer, validate_layer_against_db

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = yaml.safe_load((ROOT / "evals" / "golden" / "immunology.yaml").read_text(encoding="utf-8"))
ITEMS = GOLDEN["questions"]


@pytest.fixture(scope="module")
def layer():
    return load_layer(ROOT / GOLDEN["layer"])


def sq(**kw):
    return SemanticQuery.model_validate(kw)


def test_layer_matches_the_data(layer, immunology):
    con, _ = immunology
    assert validate_layer_against_db(layer, con) == []


def test_golden_items_are_well_formed(layer):
    assert len({q["id"] for q in ITEMS}) == len(ITEMS)
    for q in ITEMS:
        assert q["question"] and q["key_facts"], q["id"]
        if "semantic_query" in q:
            assert SemanticQuery.model_validate(q["semantic_query"]).validate_against(layer) == [], q["id"]


@pytest.mark.parametrize("item", [q for q in ITEMS if "gold_sql" in q], ids=lambda q: q["id"])
def test_gold_sql_runs(item, immunology):
    con, _ = immunology
    assert con.execute(item["gold_sql"]).fetchall(), item["id"]


@pytest.mark.parametrize("item", [q for q in ITEMS if "semantic_query" in q], ids=lambda q: q["id"])
def test_compiler_reproduces_gold(item, layer, immunology):
    """The compiler was written against diabetes; here it meets codes, 1/0 flags, a brand-name join
    and a timestamp column, with only a new YAML."""
    con, _ = immunology
    sql = compile_query(SemanticQuery.model_validate(item["semantic_query"]), layer)
    result = evaluate_sql(con, sql, item["gold_sql"])
    assert result.status == "match", f"{item['id']}: {result.reason}\n{sql}"


# ---- the quirks -------------------------------------------------------------------------------

def test_codes_never_reach_the_llm(layer, immunology):
    con, _ = immunology
    prompt = build_system_prompt(layer, build_value_index(con, layer), describe_data_range(con, layer))
    assert "payer_channel: Cash, Commercial, Medicaid, Medicare Part D" in prompt
    assert "specialty: Allergy/Immunology, Dermatology" in prompt
    assert "pharmacy_channel: Mail Order, Retail, Specialty" in prompt
    values = prompt.split("## Values that exist in the data")[1]
    for code in ("MCARE", "RHEU", "SPEC", "F2F"):
        assert code not in values


def test_planned_calls_are_not_counted(layer, immunology):
    con, _ = immunology
    q1 = {"start": "2026-01-01", "end": "2026-03-31"}
    calls = con.execute(compile_query(sq(metrics=["calls"], time=q1), layer)).fetchone()[0]
    planned = con.execute(compile_query(sq(metrics=["planned_calls"], time=q1), layer)).fetchone()[0]
    assert (calls, planned) == (796, 100)  # 896 rows in the export


def test_calls_join_products_by_brand_name(layer, immunology):
    con, _ = immunology
    rows = con.execute(compile_query(sq(metrics=["calls"], dimensions=["product_name"]), layer)).fetchall()
    assert [r[0] for r in rows] == ["Dermavio"] and rows[0][1] > 0


@pytest.fixture
def calls_on_period_end(immunology):
    """A separate copy with one extra Submitted call at 15:00 on the last day of Q1 2026."""
    con = connect()
    load_files(sorted((ROOT / "data" / "sample" / "immunology").iterdir()), con)
    con.execute("""INSERT INTO veeva_calls_export SELECT 'extra-1', TIMESTAMP '2026-03-31 15:00:00', owner_id,
                   account_id, product_detailed, call_channel, 'Submitted' FROM veeva_calls_export LIMIT 1""")
    return con


def test_timestamp_on_the_last_day_is_counted(layer, calls_on_period_end):
    """Regression: comparing a TIMESTAMP with BETWEEN DATE .. AND DATE dropped calls after midnight
    on the last day. The compiler now compares time columns as dates."""
    sql = compile_query(sq(metrics=["calls"], time={"start": "2026-01-01", "end": "2026-03-31"}), layer)
    assert calls_on_period_end.execute(sql).fetchone()[0] == 797


def test_current_formulary_uses_2099_not_null(immunology):
    con, _ = immunology
    assert con.execute("SELECT COUNT(*) FROM formulary WHERE eff_to_dt IS NULL").fetchone()[0] == 0
    item = next(q for q in ITEMS if q["id"] == "IF01")
    plans = [r[0] for r in con.execute(item["gold_sql"]).fetchall()]
    assert plans == ["Northstar Health Commercial", "Silverline Part D", "Summitline PPO"]
