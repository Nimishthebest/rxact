"""The semantic layer copilot with a scripted stand-in model (no API calls): what it shows the model,
how it checks a draft against the data, the redraft loop, and the layer comparison used to score
drafts against a reviewed layer."""

from pathlib import Path

import pytest
import yaml
from langchain_core.messages import AIMessage

from pharmasql.evals.layer_compare import compare_layers
from pharmasql.guardrails import harden_connection
from pharmasql.ingest import connect, load_files
from pharmasql.ingest.profiler import profile_dataset
from pharmasql.llm.copilot import Copilot, LayerDraft, OpenQuestion, check_draft, describe_profile, render_draft
from pharmasql.semantic import load_layer

ROOT = Path(__file__).resolve().parents[1]
REFERENCE_PATH = ROOT / "semantic_layers" / "immunology.yaml"
REFERENCE_YAML = REFERENCE_PATH.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def loaded():
    """Own connection: hardening locks it, and the shared fixture must stay usable by other tests."""
    con = connect()
    report = load_files(sorted((ROOT / "data" / "sample" / "immunology").iterdir()), con)
    profile = profile_dataset(con, report.table_names())
    return harden_connection(con), profile, report


@pytest.fixture(scope="module")
def reference():
    return load_layer(REFERENCE_PATH)


def edited(old: str, new: str) -> str:
    assert old in REFERENCE_YAML, old
    return REFERENCE_YAML.replace(old, new, 1)


class Scripted:
    def __init__(self, answers):
        self.answers, self.calls = list(answers), []

    def with_structured_output(self, schema, method, include_raw):
        assert schema is LayerDraft and method == "json_schema" and include_raw
        return self

    def invoke(self, messages):
        self.calls.append(list(messages))
        answer = self.answers.pop(0)
        return {"raw": AIMessage(content="draft"), "parsed": answer, "parsing_error": None}


def draft(layer_yaml: str) -> LayerDraft:
    return LayerDraft(layer_yaml=layer_yaml, left_out=["market_summary_wide: repeats rx_monthly"],
                      open_questions=[OpenQuestion(topic="veeva_calls_export.call_status",
                                                   question="Should Planned calls count?",
                                                   assumed="Only Submitted calls count")])


# ---- what the model sees ------------------------------------------------------------------------

def test_profile_text_shows_structure_codes_and_joins_but_no_rows(loaded):
    _, profile, report = loaded
    text = describe_profile(profile, report)
    for expected in ["### rx_monthly", "prscrbr_spclty", "RHEU", "call_status", "Planned",
                     "veeva_calls_export.product_detailed -> products.brand_nm", "wide format"]:
        assert expected in text, expected
    assert "originally" in text  # source column names are shown when they were normalised
    # statistics and short value lists only: a few hundred lines, not 36k rows
    assert len(text.splitlines()) < 200


# ---- checking drafts against the data -----------------------------------------------------------

def test_the_reviewed_layer_passes_the_draft_checks(loaded):
    con, _, _ = loaded
    layer, problems, warnings = check_draft(con, REFERENCE_YAML)
    assert layer is not None and problems == [] and warnings == []


@pytest.mark.parametrize("old, new, problem", [
    ("column: brand_nm\n", "column: brand_name\n", "column 'brand_name' not in 'products'"),
    ("agg: sum,            expr: trx_qty}", "agg: sum,            expr: trx_total}", "measure 'trx_sum': does not run"),
    ("value: Submitted}]\n    description: Number", "value: Completed}]\n    description: Number",
     "filters call_status on ['Completed'], which do not occur"),
    ("right: products,          \"on\": [[prod_cd, prod_cd]]", "right: products,          \"on\": [[prscrbr_id, prod_cd]]",
     "no match"),  # a join on the wrong column: every row unmatched
    ("tables:\n", "tables:\n  - [not, a, table\n", "does not parse"),
    ("numerator: brand_trx\n", "numerator: brand_trx_x\n", "references unknown 'brand_trx_x'"),
])
def test_draft_checks_catch_mistakes(loaded, old, new, problem):
    con, _, _ = loaded
    _, problems, warnings = check_draft(con, edited(old, new))
    assert any(problem in p for p in problems + warnings), problems + warnings


def test_unquoted_on_is_read_as_the_join_key(loaded):
    con, _, _ = loaded
    layer, problems, _ = check_draft(con, REFERENCE_YAML.replace('"on":', "on:"))
    assert problems == [] and len(layer.joins) == 7


def test_expressions_must_be_plain_expressions(loaded):
    con, _, _ = loaded
    bad = edited('expr: "own_brand_ind = 1"', 'expr: "1 FROM products; DROP TABLE products; SELECT 1"')
    _, problems, _ = check_draft(con, bad)
    assert any("not a plain SQL expression" in p for p in problems)
    assert con.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 4  # nothing ran


def test_dimension_with_no_path_to_a_fact_is_a_warning(loaded):
    con, _, _ = loaded
    extra = edited("dimensions:\n", "dimensions:\n  - {name: tier, table: formulary, column: tier_desc}\n")
    _, problems, warnings = check_draft(con, extra)
    assert problems == [] and any("'tier'" in w and "no join path" in w for w in warnings)


# ---- the copilot loop ---------------------------------------------------------------------------

def test_refuses_an_unhardened_connection(loaded):
    _, profile, _ = loaded
    with pytest.raises(ValueError, match="not hardened"):
        Copilot(Scripted([])).draft(connect(), profile)


def test_problems_go_back_to_the_model_and_the_redraft_passes(loaded):
    con, profile, report = loaded
    model = Scripted([draft(edited("column: brand_nm\n", "column: brand_name\n")), draft(REFERENCE_YAML)])
    res = Copilot(model).draft(con, profile, report, context="Our brand is Dermavio.")
    assert res.status == "passed" and res.attempts == 2 and res.problems == []
    assert "brand_name" in res.history[0][0] and res.history[1] == []
    system = model.calls[0][0].content[0]["text"]
    assert "Our brand is Dermavio." in system and "### veeva_calls_export" in system
    assert "brand_name' not in 'products'" in model.calls[1][-1].content  # the feedback message
    assert res.open_questions[0].question == "Should Planned calls count?"


def test_gives_up_after_max_attempts_and_keeps_the_problems(loaded):
    con, profile, _ = loaded
    broken = draft(edited("column: brand_nm\n", "column: brand_name\n"))
    res = Copilot(Scripted([broken] * 3)).draft(con, profile)
    assert res.status == "has_problems" and res.attempts == 3 and res.problems


def test_rendered_draft_has_the_review_header_and_parses_back(loaded, reference):
    con, profile, _ = loaded
    res = Copilot(Scripted([draft(REFERENCE_YAML)])).draft(con, profile)
    text = render_draft(res, "immunology", "test-model", "2026-12-19")
    assert text.startswith("# DRAFT semantic layer for 'immunology'")
    assert "NOT IN USE" in text and "Should Planned calls count?" in text and "assumed: Only Submitted" in text
    assert "market_summary_wide: repeats rx_monthly" in text and "Checks against the data: passed" in text
    assert yaml.safe_load(text)["name"] == reference.name


# ---- comparing a draft with a reviewed layer ----------------------------------------------------

def test_a_layer_matches_itself_fully(loaded, reference):
    con, _, _ = loaded
    c = compare_layers(con, reference, reference)
    assert c.metric_coverage == 1.0 and c.dimension_coverage == 1.0
    assert not c.extra_metrics and not c.extra_dimensions


def test_names_and_labels_do_not_matter_but_meanings_do(loaded, reference):
    con, _, _ = loaded
    variant = edited("{name: nbrx, label: NBRx,", "{name: new_to_brand_rx, label: NBRx,")
    variant = variant.replace("denominator: nbrx,", "denominator: new_to_brand_rx,")
    variant = variant.replace("WHEN 'F2F' THEN 'In-Person'", "WHEN 'F2F' THEN 'Face to face'")
    variant = variant.replace("sample_values: [Email, In-Person, Remote]", "sample_values: [Email, Face to face, Remote]")
    # and a real difference: calls that also counts Planned calls
    old_calls = "measure: call_count\n    filters: [{dimension: call_status, op: \"=\", value: Submitted}]\n    description: Number"
    assert old_calls in variant
    variant = variant.replace(old_calls, "measure: call_count\n    description: Number")
    c = compare_layers(con, reference, load_layer_text(variant))
    by_ref = {m.reference: m for m in c.metrics}
    assert by_ref["nbrx"].matches == ["new_to_brand_rx"]          # renamed, same number
    assert by_ref["calls"].matches == []                          # counts planned calls too
    assert by_ref["calls_per_hcp"].matches == []                  # built on it, so it differs as well
    dims = {d.reference: d.matches for d in c.dimensions}
    assert dims["call_channel"] == ["call_channel"]               # relabelled, same grouping
    report = c.report()
    assert "MISSING calls" in report and "ok  nbrx" in report


def load_layer_text(text: str):
    from pharmasql.semantic import SemanticLayer

    return SemanticLayer.model_validate(yaml.safe_load(text))
