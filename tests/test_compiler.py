"""The compiler must reproduce the golden answers, refuse what it cannot do, and never double count."""

from datetime import date
from pathlib import Path

import pytest
import yaml

from pharmasql.compiler import CompileError, compile_query, previous_period
from pharmasql.evals import check_read_only, evaluate_sql
from pharmasql.semantic import SemanticQuery, load_layer

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = yaml.safe_load((ROOT / "evals" / "golden" / "diabetes.yaml").read_text(encoding="utf-8"))
# Items whose gold_sql answers a DIFFERENT reading than their semantic_query (see their notes):
NOT_EQUIVALENT = {
    "H04": "gold gives full-year ranking + both halves; semantic_query is H2 vs H1 (checked separately below)",
    "H07": "gold pivots in-person calls into a column; semantic_query groups by call_type",
    "H09": "decompose item: semantic_query covers only the Commercial half",
}
ITEMS = [q for q in GOLDEN["questions"] if "semantic_query" in q and q["id"] not in NOT_EQUIVALENT]


@pytest.fixture(scope="module")
def layer():
    return load_layer(ROOT / GOLDEN["layer"])


def sq(**kwargs) -> SemanticQuery:
    return SemanticQuery.model_validate(kwargs)


def run(con, query, layer):
    return con.execute(compile_query(query, layer)).fetchall()


# ---- golden equivalence: the main proof the compiler is right -------------------------------

@pytest.mark.parametrize("item", ITEMS, ids=lambda q: q["id"])
def test_compiled_sql_matches_gold(item, layer, diabetes):
    con, _ = diabetes
    sql = compile_query(SemanticQuery.model_validate(item["semantic_query"]), layer)
    assert check_read_only(sql) is None
    result = evaluate_sql(con, sql, item["gold_sql"])
    assert result.status == "match", f"{item['id']}: {result.reason}\n{sql}"


def test_h04_halves_match_gold_columns(layer, diabetes):
    con, _ = diabetes
    item = next(q for q in GOLDEN["questions"] if q["id"] == "H04")
    gold = {r[0]: r for r in con.execute(item["gold_sql"]).fetchall()}  # territory, trx_2025, nbrx_2025, trx_h1, trx_h2, ...
    query = SemanticQuery.model_validate(item["semantic_query"])
    cols = query.output_columns()
    for row in run(con, query, layer):
        r = dict(zip(cols, row))
        g = gold[r["territory_name"]]
        assert (r["trx"], r["trx_previous"]) == (g[4], g[3])


# ---- correctness beyond the golden set --------------------------------------------------------

def test_two_fact_tables_do_not_double_count(layer, diabetes):
    """TRx and calls by region, in one query, must equal each asked for alone."""
    con, _ = diabetes
    time = {"start": "2025-01-01", "end": "2025-12-31"}
    both = {r[0]: r[1:] for r in run(con, sq(metrics=["trx", "calls"], dimensions=["region"], time=time), layer)}
    trx = dict(run(con, sq(metrics=["trx"], dimensions=["region"], time=time), layer))
    calls = dict(run(con, sq(metrics=["calls"], dimensions=["region"], time=time), layer))
    assert both == {region: (trx[region], calls[region]) for region in trx}


def test_brand_plus_competitors_equals_market(layer, diabetes):
    con, _ = diabetes
    time = {"start": "2025-01-01", "end": "2025-12-31"}
    total = run(con, sq(metrics=["trx"], time=time), layer)[0][0]
    ours = run(con, sq(metrics=["trx"], time=time,
                       filters=[{"dimension": "is_our_brand", "op": "=", "value": True}]), layer)[0][0]
    theirs = run(con, sq(metrics=["trx"], time=time,
                         filters=[{"dimension": "is_our_brand", "op": "=", "value": False}]), layer)[0][0]
    assert ours + theirs == total and 0 < ours < total


def test_last_n_with_previous_period(layer, diabetes):
    con, _ = diabetes
    row = run(con, sq(metrics=["nbrx"], time={"last_n": 4, "last_n_unit": "week",
                                              "compare_to": "previous_period"}), layer)[0]
    weeks = con.execute("SELECT SUM(nbrx) FROM rx_weekly GROUP BY week_ending_date "
                        "ORDER BY week_ending_date DESC LIMIT 8").fetchall()
    assert row[0] == sum(w[0] for w in weeks[:4])
    assert row[1] == sum(w[0] for w in weeks[4:])


def test_year_to_date_starts_in_january(layer, diabetes):
    con, _ = diabetes
    rows = run(con, sq(metrics=["trx"], time={"period_to_date": "ytd", "grain": "month"}), layer)
    assert [r[0] for r in rows] == [date(2026, m, 1) for m in range(1, 7)]


def test_filter_values_are_case_insensitive(layer, diabetes):
    con, _ = diabetes
    a = run(con, sq(metrics=["trx"], filters=[{"dimension": "product_name", "value": "glucavex"}]), layer)
    b = run(con, sq(metrics=["trx"], filters=[{"dimension": "product_name", "value": "Glucavex"}]), layer)
    assert a == b and a[0][0] > 0


def test_filter_values_cannot_inject_sql(layer, diabetes):
    con, _ = diabetes
    evil = "x' OR '1'='1"
    sql = compile_query(sq(metrics=["trx"], filters=[{"dimension": "territory_name", "value": evil}]), layer)
    assert check_read_only(sql) is None
    assert con.execute(sql).fetchall() == [(None,)]  # matched nothing, did not widen the filter


# ---- refusals: specific errors the LLM can act on ---------------------------------------------

@pytest.mark.parametrize("query, message", [
    (dict(metrics=["trx"], dimensions=["call_type"]), "no join path"),
    (dict(metrics=["trx"], time={"grain": "day"}), "cannot be grouped by day"),
    (dict(metrics=["trx"], time={"start": "2026-04-01", "end": "2026-06-30", "grain": "month",
                                 "compare_to": "previous_period"}), "compare_to cannot be combined"),
    (dict(metrics=["trx"], time={"start": "2026-04-01", "compare_to": "previous_period"}), "both a start and an end"),
    (dict(metrics=["share_of_voice"]), "unknown metric"),
    (dict(metrics=["trx"], filters=[{"dimension": "product_name", "value": "Glucavexx"}]), "not found"),
    (dict(cannot_express=True, reason="needs set logic"), "cannot_express"),
])
def test_uncompilable_queries_raise_clear_errors(query, message, layer):
    with pytest.raises(CompileError, match=message):
        compile_query(SemanticQuery.model_validate(query), layer)


# ---- comparison windows ----------------------------------------------------------------------

@pytest.mark.parametrize("start, end, expected", [
    (date(2026, 4, 1), date(2026, 6, 30), (date(2026, 1, 1), date(2026, 3, 31))),    # Q2 -> Q1
    (date(2025, 7, 1), date(2025, 12, 31), (date(2025, 1, 1), date(2025, 6, 30))),   # H2 -> H1
    (date(2026, 3, 1), date(2026, 3, 31), (date(2026, 2, 1), date(2026, 2, 28))),    # Mar -> Feb
    (date(2026, 1, 1), date(2026, 12, 31), (date(2025, 1, 1), date(2025, 12, 31))),  # year -> year
    (date(2026, 6, 10), date(2026, 6, 16), (date(2026, 6, 3), date(2026, 6, 9))),    # 7 days -> 7 days
])
def test_previous_period(start, end, expected):
    assert previous_period(start, end) == expected
