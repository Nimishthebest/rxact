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
    assert run(by_id["S08"]["gold_sql"])[-1][0] == "West"  # lowest share; key_facts once said South Central
    assert run(by_id["H08"]["gold_sql"])[0][0] == "Commercial"


def test_key_facts_match_the_data(diabetes):
    """Every checkable claim in key_facts, re-derived from the data with independent SQL.
    The answer judge grades against these, so a wrong fact would mark correct answers down."""
    con, _ = diabetes
    run = lambda sql: con.execute(sql).fetchall()  # noqa: E731
    gold = {q["id"]: run(q["gold_sql"]) for q in ITEMS if "gold_sql" in q}
    rx = "rx_weekly JOIN product_master USING (product_id) JOIN payer_plans USING (plan_id)"

    # S-items: shapes and rankings
    assert [len(gold[i]) for i in ("S03", "S04", "S05", "S06", "S10", "S15")] == [3, 5, 5, 4, 5, 5]
    shares = [r[1] for r in gold["S09"]]
    assert len(shares) == 12 and round(shares[0], 2) == 0.12 and round(shares[-1], 2) == 0.17
    assert [r[0] for r in gold["S12"]][:2] == ["Commercial", "Medicare Part D"]
    retail = dict(gold["S13"])["Retail"] / sum(v for _, v in gold["S13"])
    assert retail > 0.75
    assert gold["S14"][0][0] == "In-Person" and 0.55 < gold["S14"][0][1] / sum(v for _, v in gold["S14"]) < 0.65
    assert round(gold["S17"][0][0]) == 5743
    assert gold["S18"][0][0] == "Target"
    assert len(gold["S20"]) == 8 and str(gold["S20"][-1][0]) == "2026-06-26"

    # H02: plans and payer mix
    assert {r[1]: r[0] for r in reversed(gold["H02"])} == {"Glucavex": "Northstar Health Commercial",
                                                            "Sitrova": "Northstar Health Commercial"}
    mix = dict((p, (round(gov, 2), round(com, 2))) for p, gov, com in run(
        f"SELECT product_name, SUM(trx) FILTER (WHERE payer_channel IN ('Medicare Part D', 'Medicaid')) / SUM(trx), "
        f"SUM(trx) FILTER (WHERE payer_channel = 'Commercial') / SUM(trx) FROM {rx} "
        f"WHERE product_name IN ('Glucavex', 'Sitrova') GROUP BY 1"))
    assert mix["Sitrova"][0] == 0.50 and mix["Glucavex"][0] == 0.39
    assert run(f"SELECT payer_channel FROM {rx} WHERE product_name = 'Sitrova' "
               f"GROUP BY 1 ORDER BY SUM(trx) DESC LIMIT 1") == [("Commercial",)]

    # H03: TRx per week by month in 2026, lowest in February
    per_week = run("SELECT DATE_TRUNC('month', week_ending_date), SUM(trx) / COUNT(DISTINCT week_ending_date) "
                   "FROM rx_weekly JOIN product_master USING (product_id) WHERE product_name = 'Glucavex' "
                   "AND week_ending_date >= '2026-01-01' GROUP BY 1 ORDER BY 1")
    values = [v for _, v in per_week]
    assert round(values[0]) == 83 and round(values[-1]) == 96 and values.index(min(values)) == 1

    # H04: every territory grew H1 -> H2; NBRx down in the top three
    assert sum(r[4] > r[3] for r in gold["H04"]) == 20
    assert all(r[6] <= r[5] for r in gold["H04"][:3])

    # H05 / H06: formulary
    h05 = {r[0]: r[1:] for r in gold["H05"]}
    assert h05["Normaglyn"][1] == 9 and h05["Glucavex"][0] == 2 and h05["Sitrova"][1] == 0
    current_np = ("FROM formulary_status JOIN product_master USING (product_id) JOIN payer_plans USING (plan_id) "
                  "WHERE effective_end_date IS NULL AND formulary_tier = 'Non-Preferred'")
    assert run(f"SELECT plan_name, COUNT(*) {current_np} GROUP BY 1 ORDER BY 2 DESC LIMIT 1") == [("Silverline Part D", 2)]
    assert run(f"SELECT product_name, COUNT(*) {current_np} GROUP BY 1 ORDER BY 2 DESC LIMIT 1") == [("Glucavex", 5)]

    # H07: calls are Glucavex only; top in-person reps
    assert run("SELECT DISTINCT product_name FROM call_activity JOIN product_master USING (product_id)") == [("Glucavex",)]
    assert [r[0] for r in sorted(gold["H07"], key=lambda r: -r[2])[:2]] == ["Kabir Shah", "Chloe Cole"]

    # H08 / H09 / H10
    assert [round(r[1], 2) for r in gold["H08"]] == [0.20, 0.17]
    assert gold["H09"][0][0] == "West - WA"
    assert max(gold["H09"], key=lambda r: r[3])[0] == "Southeast - NC"
    assert max(gold["H09"], key=lambda r: r[4])[0] == "Northeast - MA"
    assert gold["H10"][0] == ("Southeast", 22)


def test_added_questions_match_answers_worked_out_separately(diabetes):
    """The 14 number questions added in December 2026: these values were also computed in pandas from the raw tables."""
    con, _ = diabetes
    gold = {q["id"]: con.execute(q["gold_sql"]).fetchall() for q in ITEMS if "gold_sql" in q}
    assert dict(gold["S21"]) == {"Primary Care": 444, "Endocrinology": 338, "Internal Medicine": 236, "Cardiology": 47, "Nephrology": 46}
    assert {r: round(v, 4) for r, v in gold["S24"]} == {"Midwest": 11.5, "Northeast": 11.4545, "South Central": 12.5849, "Southeast": 12.5323, "West": 12.375}
    assert dict(gold["F02"]) == {"Normaglyn": 9, "Sitrova": 8, "Dapravex": 8, "Glucavex": 3}
    assert gold["F03"] == [("State Medicaid Fee-for-Service",)]
    assert [(p, str(d)) for p, d in gold["F04"]] == [("Summitline PPO", "2025-01-01"), ("Northstar Health Commercial", "2025-07-01"),
                                                     ("Northstar Medicare Advantage PD", "2026-01-01")]
    assert sorted(gold["F08"]) == [("Midwest", "H00025", 66), ("Northeast", "H00056", 70), ("South Central", "H00034", 43),
                                   ("Southeast", "H00049", 65), ("West", "H00228", 53)]
    assert sorted(v for v, in gold["F10"]) == [297, 478, 676, 932, 1223, 1495, 1789, 2130, 2468, 2866, 3179, 3517]
    assert {i: gold[i][0][0] for i in ("S22", "S23", "F05", "F06", "F07", "F09", "F11")} == {
        "S22": 2102, "S23": 233, "F05": 2, "F06": 56, "F07": 19, "F09": 65, "F11": 3}
