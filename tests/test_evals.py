"""The eval harness must grade fairly: lenient on form (order, names, extra columns), strict on values."""

import datetime as dt
from decimal import Decimal
from pathlib import Path

import pytest

from pharmasql.baseline.naive import describe_schema, strip_fences
from pharmasql.evals import (QueryResult, SystemOutput, check_read_only, compare_results, evaluate_sql, load_golden,
                             run_eval, summarise)

ROOT = Path(__file__).resolve().parents[1]
GOLD = QueryResult(columns=["region", "nbrx"], rows=[("West", 120), ("South", 80)])


def result(columns, rows):
    return QueryResult(columns=columns, rows=rows)


# ---- compare_results --------------------------------------------------------------------------

def test_identical_results_match():
    assert compare_results(GOLD, GOLD).status == "match"


def test_row_order_and_column_names_are_ignored():
    pred = result(["reg", "total"], [("South", 80), ("West", 120)])
    assert compare_results(GOLD, pred).status == "match"


def test_column_order_and_extra_columns_are_allowed():
    pred = result(["total", "product", "region"], [(120, "Glucavex", "West"), (80, "Glucavex", "South")])
    assert compare_results(GOLD, pred).status == "match"


def test_numeric_types_and_float_noise_are_normalised():
    gold = result(["share"], [(0.123456789,), (10,)])
    pred = result(["share"], [(0.12345679,), (Decimal("10.00"),)])
    assert compare_results(gold, pred).status == "match"


def test_midnight_timestamp_equals_date():
    gold = result(["month"], [(dt.datetime(2025, 7, 1),)])
    pred = result(["month"], [(dt.date(2025, 7, 1),)])
    assert compare_results(gold, pred).status == "match"


@pytest.mark.parametrize("pred, reason", [
    (result(["region", "nbrx"], [("West", 121), ("South", 80)]), "no column matches"),
    (result(["region", "nbrx"], [("West", 120)]), "number of rows"),
    (result(["nbrx"], [(120,), (80,)]), "fewer columns"),
    (result(["region", "nbrx"], [("West", 80), ("South", 120)]), "do not line up"),
])
def test_wrong_answers_do_not_match(pred, reason):
    c = compare_results(GOLD, pred)
    assert c.status == "mismatch" and reason in c.reason


@pytest.mark.parametrize("column, gold, pred, status", [
    ("trx_change_pct", [0.0396039], [3.96], "match"),              # the same change, written as a percentage
    ("market_share", [0.1821766, 0.25], [18.2, 25.0], "match"),
    ("market_share", [0.1821766], [37.2], "mismatch"),              # another definition of the market
    ("market_share", [0.1821766], [18.3], "mismatch"),
    ("market_share", [0.1821766], [18], "mismatch"),                # too coarse to tell
    ("trx", [0.345], [34.5], "mismatch"),                           # only shares and percentages may be rescaled
])
def test_a_share_may_be_written_as_a_percentage(column, gold, pred, status):
    assert compare_results(result([column], [(v,) for v in gold]), result(["x"], [(v,) for v in pred])).status == status


def test_percentages_must_line_up_with_their_rows():
    gold = result(["region", "market_share"], [("West", 0.125), ("South", 0.148)])
    assert compare_results(gold, result(["r", "pct"], [("South", 14.8), ("West", 12.5)])).status == "match"
    assert compare_results(gold, result(["r", "pct"], [("South", 12.5), ("West", 14.8)])).status == "mismatch"


def test_asking_back_is_right_only_where_the_item_says_so(diabetes):
    con, _ = diabetes
    _, items = load_golden(ROOT / "evals" / "golden" / "diabetes.yaml")
    picked = [i for i in items if i.id in ("H01", "S01")]
    results = run_eval(lambda q: SystemOutput(route="clarify"), picked, con, workers=1)
    assert {r.id: r.comparison.status for r in results} == {"H01": "match", "S01": "no_sql"}


# ---- safety -----------------------------------------------------------------------------------

@pytest.mark.parametrize("sql", ["SELECT 1", "WITH a AS (SELECT 1) SELECT * FROM a",
                                 "SELECT 1 EXCEPT SELECT 2"])
def test_read_only_queries_pass(sql):
    assert check_read_only(sql) is None


@pytest.mark.parametrize("sql", ["DROP TABLE rx_weekly", "SELECT 1; DROP TABLE rx_weekly",
                                 "DELETE FROM rx_weekly", "INSERT INTO t VALUES (1)"])
def test_writes_and_multiple_statements_are_rejected(sql):
    assert check_read_only(sql) is not None


def test_evaluate_sql_statuses(diabetes):
    con, _ = diabetes
    gold = "SELECT COUNT(*) FROM product_master"
    assert evaluate_sql(con, gold, gold).status == "match"
    assert evaluate_sql(con, "SELECT * FROM no_such_table", gold).status == "error"
    assert evaluate_sql(con, "DROP TABLE product_master", gold).status == "invalid"
    assert evaluate_sql(con, None, gold).status == "no_sql"
    assert evaluate_sql(con, "SELECT 1", None).status == "not_scored"


# ---- the whole loop, with a fake "system" -----------------------------------------------------

def test_gold_system_scores_perfectly(diabetes):
    con, _ = diabetes
    _, items = load_golden(ROOT / "evals" / "golden" / "diabetes.yaml")
    by_question = {i.question: i.gold_sql for i in items}
    results = run_eval(by_question.get, items, con, workers=2)
    summary = summarise(results)
    assert summary["execution_accuracy"] == 1.0
    assert summary["error_rate"] == 0.0
    assert {r.comparison.status for r in results} == {"match", "not_scored"}


def test_failing_system_is_recorded_not_raised(diabetes):
    con, _ = diabetes
    _, items = load_golden(ROOT / "evals" / "golden" / "diabetes.yaml")

    def broken(question):
        raise RuntimeError("API down")

    results = run_eval(broken, items[:3], con, workers=1)
    assert all(r.comparison.status == "no_sql" and "API down" in r.generation_error for r in results)


def test_routes_are_scored_against_expected_path(diabetes):
    con, _ = diabetes
    _, items = load_golden(ROOT / "evals" / "golden" / "diabetes.yaml")
    expected = {"semantic": "semantic", "decompose": "decompose", "clarify": "clarify",
                "refuse": "refuse", "fallback": "unsupported"}
    by_id = {i.id: i for i in items}

    def router(question):  # right for every item except S01, which it sends to "refuse"
        item = next(i for i in items if i.question == question)
        route = "refuse" if item.id == "S01" else expected[item.expected_path]
        return SystemOutput(sql=item.gold_sql if route == "semantic" else None, route=route)

    summary = summarise(run_eval(router, items, con, workers=2))
    assert summary["routing_accuracy"] == pytest.approx((len(items) - 1) / len(items))
    assert summary["routing_accuracy_refuse"] == 1.0 and summary["routing_accuracy_fallback"] == 1.0
    assert summary["routing_accuracy_semantic"] < 1.0 and by_id["S01"].expected_path == "semantic"


# ---- baseline helpers -------------------------------------------------------------------------

@pytest.mark.parametrize("text", ["SELECT 1", "```sql\nSELECT 1;\n```", "Here you go:\n```\nSELECT 1\n```\nDone.",
                                  "SELECT 1;\n```", "```sql\nSELECT 1"])
def test_strip_fences(text):
    assert strip_fences(text) == "SELECT 1"


def test_describe_schema_lists_tables(diabetes):
    con, _ = diabetes
    schema = describe_schema(con)
    assert "rx_weekly(" in schema and "week_ending_date DATE" in schema
