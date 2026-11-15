"""The hand-written diabetes semantic layer: loads cleanly, matches the real data, and the
database checker catches realistic mistakes."""

from pathlib import Path

import pytest
import yaml

from pharmasql.semantic import SemanticLayer, SemanticQuery, load_layer, validate_layer_against_db

LAYER_PATH = Path(__file__).resolve().parents[1] / "semantic_layers" / "diabetes.yaml"


@pytest.fixture(scope="module")
def layer():
    return load_layer(LAYER_PATH)


def _broken(edit) -> SemanticLayer:
    """Load the real YAML, apply one deliberate mistake, rebuild the layer."""
    data = yaml.safe_load(LAYER_PATH.read_text(encoding="utf-8"))
    edit(data)
    return SemanticLayer.model_validate(data)


def test_layer_loads_and_has_core_metrics(layer):
    names = {m.name for m in layer.metrics}
    assert {"trx", "nrx", "nbrx", "market_share", "nbrx_share", "calls", "trx_30d_eq"} <= names
    assert layer.base_measures("market_share") == {"trx_sum"}


def test_layer_matches_the_real_data(layer, diabetes):
    con, _ = diabetes
    assert validate_layer_against_db(layer, con) == []


def test_checker_catches_a_wrong_column(diabetes):
    def edit(d):
        next(x for x in d["dimensions"] if x["name"] == "region")["column"] = "regon"
    errors = validate_layer_against_db(_broken(edit), diabetes[0])
    assert any("'regon' not in 'territory_alignment'" in e for e in errors)


def test_checker_catches_a_formula_that_does_not_run(diabetes):
    def edit(d):
        next(x for x in d["measures"] if x["name"] == "trx_sum")["expr"] = "total_rx"
    errors = validate_layer_against_db(_broken(edit), diabetes[0])
    assert any("measure 'trx_sum'" in e for e in errors)


def test_checker_catches_a_join_that_would_multiply_rows(diabetes):
    # rx_weekly -> formulary_status on plan_id: formulary has many rows per plan
    def edit(d):
        d["joins"].append({"left": "rx_weekly", "right": "formulary_status",
                           "on": [["plan_id", "plan_id"]], "relationship": "many_to_one"})
    errors = validate_layer_against_db(_broken(edit), diabetes[0])
    assert any("would multiply rows" in e for e in errors)


def test_checker_catches_fake_sample_values(diabetes):
    def edit(d):
        next(x for x in d["dimensions"] if x["name"] == "region")["sample_values"].append("Mars")
    errors = validate_layer_against_db(_broken(edit), diabetes[0])
    assert any("Mars" in e for e in errors)


def test_real_questions_validate_against_the_layer(layer):
    good = SemanticQuery(metrics=["market_share"], dimensions=["region"],
                         time={"start": "2026-04-01", "end": "2026-06-30"})
    assert good.validate_against(layer) == []

    typo = SemanticQuery(metrics=["trx"], filters=[{"dimension": "product_name", "value": "Glucavexx"}])
    assert any("Glucavexx" in e for e in typo.validate_against(layer))
