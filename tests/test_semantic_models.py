"""Contracts: the SemanticLayer validates its own references; SemanticQuery validates against a layer."""

import pytest

from pharmasql.semantic import SemanticLayer, SemanticQuery

LAYER = {
    "name": "mini",
    "tables": [{"name": "rx", "kind": "fact", "time_column": "week"},
               {"name": "product", "kind": "dimension", "primary_key": ["product_id"]}],
    "joins": [{"left": "rx", "right": "product", "on": [["product_id", "product_id"]]}],
    "dimensions": [{"name": "product_name", "table": "product", "column": "name",
                    "sample_values": ["Glucavex", "Sitrova"]},
                   {"name": "is_our_brand", "table": "product", "expr": "promoted = 'Y'", "type": "boolean"}],
    "measures": [{"name": "trx_sum", "table": "rx", "agg": "sum", "expr": "trx"}],
    "metrics": [{"name": "trx", "type": "simple", "measure": "trx_sum"},
                {"name": "brand_trx", "type": "simple", "measure": "trx_sum",
                 "filters": [{"dimension": "is_our_brand", "value": True}]},
                {"name": "market_share", "type": "ratio", "numerator": "brand_trx", "denominator": "trx"}],
}


def test_valid_layer_loads():
    layer = SemanticLayer.model_validate(LAYER)
    assert layer.base_measures("market_share") == {"trx_sum"}


def test_unknown_reference_is_rejected():
    bad = {**LAYER, "metrics": [{"name": "x", "type": "simple", "measure": "nope"}]}
    with pytest.raises(ValueError, match="unknown 'nope'"):
        SemanticLayer.model_validate(bad)


def test_metric_cycle_is_rejected():
    bad = {**LAYER, "metrics": [{"name": "a", "type": "ratio", "numerator": "b", "denominator": "b"},
                                {"name": "b", "type": "ratio", "numerator": "a", "denominator": "a"}]}
    with pytest.raises(ValueError, match="cycle"):
        SemanticLayer.model_validate(bad)


def test_query_validation_gives_specific_errors():
    layer = SemanticLayer.model_validate(LAYER)
    q = SemanticQuery(metrics=["scripts"], filters=[{"dimension": "product_name", "value": "Glucavexx"}])
    errors = q.validate_against(layer)
    assert any("unknown metric 'scripts'" in e for e in errors)
    assert any("Glucavexx" in e and "Known values" in e for e in errors)


def test_good_query_has_no_errors_and_named_outputs():
    layer = SemanticLayer.model_validate(LAYER)
    q = SemanticQuery(metrics=["trx"], dimensions=["product_name"],
                      time={"start": "2026-04-01", "end": "2026-06-30", "compare_to": "previous_period"},
                      order_by=[{"field": "trx_change_pct"}], limit=5)
    assert q.validate_against(layer) == []
    assert q.output_columns() == ["product_name", "trx", "trx_previous", "trx_change", "trx_change_pct"]


def test_cannot_express_needs_reason():
    with pytest.raises(ValueError):
        SemanticQuery(cannot_express=True)
    assert SemanticQuery(cannot_express=True, reason="needs switching logic").metrics == []
