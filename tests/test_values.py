"""The value index must reflect the real data, find spelling variants without false alarms,
and (with approved aliases) make messy data give the same answers as clean data."""

from pathlib import Path

import pytest

from pharmasql.compiler import CompileError, compile_query
from pharmasql.ingest import connect, load_files
from pharmasql.semantic import (Dimension, SemanticQuery, build_value_index, load_layer, suggested_aliases,
                                validate_layer_against_db)
from pharmasql.semantic.values import _could_be_typo, edit_distance

ROOT = Path(__file__).resolve().parents[1]
RETAIL_TYPOS = {"RETAIL": 40, "Retail ": 25, "Retial": 7}  # variant -> number of rx rows to rewrite


@pytest.fixture(scope="module")
def layer():
    return load_layer(ROOT / "semantic_layers" / "diabetes.yaml")


@pytest.fixture(scope="module")
def index(layer, diabetes):
    con, _ = diabetes
    return build_value_index(con, layer)


@pytest.fixture(scope="module")
def messy(diabetes):
    """A separate copy of the diabetes data with typos written into dispensing_channel."""
    con = connect()
    load_files(sorted((ROOT / "data" / "sample" / "diabetes").iterdir()), con)
    for variant, n in RETAIL_TYPOS.items():
        con.execute(f"""UPDATE rx_weekly SET dispensing_channel = ? WHERE rowid IN (
                          SELECT rowid FROM rx_weekly WHERE dispensing_channel = 'Retail' LIMIT {n})""", [variant])
    return con


def with_aliases(layer, dimension: str, aliases: dict[str, list[str]]):
    dims = [d.model_copy(update={"value_aliases": aliases}) if d.name == dimension else d for d in layer.dimensions]
    return layer.model_copy(update={"dimensions": dims})


def sq(**kwargs):
    return SemanticQuery.model_validate(kwargs)


# ---- index from the real data ---------------------------------------------------------------

def test_index_lists_real_values(index):
    assert set(index.values("product_name")) == {"Dapravex", "Glucavex", "Normaglyn", "Sitrova"}
    assert index.dimensions["hcp_id"].distinct == 300
    assert "is_our_brand" not in index.dimensions  # booleans / numerics are not indexed


def test_clean_data_has_no_false_variants(index):
    """NY/NJ territories, Midwest A/B districts, Southeast/Northeast regions are all different."""
    assert index.variant_groups() == []


def test_prompt_lists_short_sets_and_summarises_long_ones(index):
    text = index.describe_for_prompt()
    assert "product_name: Dapravex, Glucavex, Normaglyn, Sitrova" in text
    assert "hcp_id: 300 values (checked on lookup)" in text


@pytest.mark.parametrize("a, b, typo", [
    ("Retail", "Retial", True), ("Retail", "Retal", True), ("Glucavex", "Glucavx", True),
    ("Mail Order", "Mail Ordr", True), ("In-Person", "In Person", True), ("Mail Order", "MailOrder", True),
    ("Northeast - NY", "Northeast - NJ", False), ("Midwest A", "Midwest B", False),
    ("Southeast", "Northeast", False), ("Territory 1", "Territory 11", False),
    ("Dapravex", "Glucavex", False), ("Primary Care", "Pulmonary Care", False), ("Cash", "Case", False),
])
def test_typo_detection(a, b, typo):
    assert _could_be_typo(a, b) is typo


def test_edit_distance_counts_a_swap_as_one():
    assert edit_distance("retail", "retial") == 1
    assert edit_distance("glucavex", "glucavx") == 1


# ---- values in questions ----------------------------------------------------------------------

def test_question_values_resolve_to_data_spelling(layer, index, diabetes):
    con, _ = diabetes
    a = compile_query(sq(metrics=["trx"], filters=[{"dimension": "region", "value": "northeast"}]), layer, values=index)
    assert "'Northeast'" in a and con.execute(a).fetchone()[0] > 0


@pytest.mark.parametrize("dimension, value, message", [
    ("product_name", "Ozempic", "Known values: ['Dapravex', 'Glucavex', 'Normaglyn', 'Sitrova']"),
    ("product_name", "Glucavx", "Did you mean: Glucavex?"),
    ("plan_name", "Nothstar Health Commercial", "Did you mean: Northstar Health Commercial"),
])
def test_unknown_values_get_helpful_errors(layer, index, dimension, value, message):
    with pytest.raises(CompileError, match="does not exist") as e:
        compile_query(sq(metrics=["trx"], filters=[{"dimension": dimension, "value": value}]), layer, values=index)
    assert message in str(e.value)


def test_index_beats_stale_sample_values(layer, index, diabetes):
    """A drug that is in the data but missing from the YAML: the YAML rejects it, the index accepts it."""
    con, _ = diabetes
    stale = layer.model_copy(update={"dimensions": [
        d.model_copy(update={"sample_values": ["Dapravex", "Glucavex", "Normaglyn"]}) if d.name == "product_name" else d
        for d in layer.dimensions]})
    query = sq(metrics=["trx"], filters=[{"dimension": "product_name", "value": "Sitrova"}])
    with pytest.raises(CompileError):
        compile_query(query, stale)
    assert con.execute(compile_query(query, stale, values=index)).fetchone()[0] > 0


# ---- messy data: detect, approve, get the clean answer back -----------------------------------

def test_messy_data_variants_are_detected(layer, messy):
    groups = {g.kind: g for g in build_value_index(messy, layer).variant_groups()}
    assert groups["case_or_space"].canonical == "Retail"
    assert set(groups["case_or_space"].variants) == {"RETAIL", "Retail "}
    assert groups["case_or_space"].confidence == "auto"
    assert groups["spelling"].variants == ["Retial"] and groups["spelling"].confidence == "review"
    suggestion = suggested_aliases(list(groups.values()))
    assert set(suggestion["dispensing_channel"]["Retail"]) == {"RETAIL", "Retail ", "Retial"}


def test_aliases_give_the_clean_answer_on_messy_data(layer, diabetes, messy):
    clean_con, _ = diabetes
    by_channel = sq(metrics=["trx"], dimensions=["dispensing_channel"])
    retail_only = sq(metrics=["trx"], filters=[{"dimension": "dispensing_channel", "value": "Retail"}])
    clean = dict(clean_con.execute(compile_query(by_channel, layer)).fetchall())

    # Without aliases the messy data silently undercounts Retail and shows extra channels
    raw = dict(messy.execute(compile_query(by_channel, layer)).fetchall())
    assert raw["Retail"] < clean["Retail"] and len(raw) == 5

    # With approved aliases the answers are exactly the clean ones
    fixed = with_aliases(layer, "dispensing_channel", {"Retail": list(RETAIL_TYPOS)})
    assert dict(messy.execute(compile_query(by_channel, fixed)).fetchall()) == clean
    assert messy.execute(compile_query(retail_only, fixed)).fetchone()[0] == clean["Retail"]
    # filtering on a raw variant means the same thing as filtering on the canonical value
    typo_filter = sq(metrics=["trx"], filters=[{"dimension": "dispensing_channel", "value": "Retial"}])
    assert messy.execute(compile_query(typo_filter, fixed)).fetchone()[0] == clean["Retail"]


def test_alias_rules_are_checked(layer, messy):
    with pytest.raises(ValueError, match="listed under both"):
        Dimension(name="x", table="t", column="c", value_aliases={"A": ["a1"], "B": ["a1"]})
    with pytest.raises(ValueError, match="both a canonical value and a variant"):
        Dimension(name="x", table="t", column="c", value_aliases={"A": ["B"], "B": []})
    stale = with_aliases(layer, "dispensing_channel", {"Retail": ["Retale"]})
    assert any("value_aliases variants not found" in e for e in validate_layer_against_db(stale, messy))
