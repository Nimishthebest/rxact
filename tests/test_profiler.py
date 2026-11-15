"""Profiler: roles, fact/dimension guesses and join candidates on both datasets."""

from pharmasql.ingest import profile_dataset


def _roles(profile, table):
    return {c.name: c.role for c in profile.table(table).columns}


def _joins(profile):
    return {(j.left, j.left_column, j.right, j.right_column) for j in profile.joins}


def test_diabetes_roles_and_kinds(diabetes):
    p = profile_dataset(diabetes[0])
    roles = _roles(p, "rx_weekly")
    assert roles["trx"] == roles["nrx"] == roles["nbrx"] == "measure"
    assert roles["week_ending_date"] == "time"
    assert roles["hcp_id"] == "id"
    assert _roles(p, "hcp_master")["decile"] == "dimension"
    assert _roles(p, "product_master")["product_name"] == "dimension"
    assert p.table("rx_weekly").likely_kind == "fact"
    assert p.table("call_activity").likely_kind == "fact"
    assert p.table("hcp_master").likely_kind == "dimension"


def test_diabetes_joins(diabetes):
    j = _joins(profile_dataset(diabetes[0]))
    assert ("rx_weekly", "hcp_id", "hcp_master", "hcp_id") in j
    assert ("rx_weekly", "product_id", "product_master", "product_id") in j
    assert ("hcp_master", "territory_id", "territory_alignment", "territory_id") in j
    assert ("call_activity", "product_id", "product_master", "product_id") in j
    assert ("rx_weekly", "plan_id", "payer_plans", "plan_id") in j
    assert ("formulary_status", "plan_id", "payer_plans", "plan_id") in j


def test_immunology_finds_joins_by_value_not_name(immunology):
    p = profile_dataset(immunology[0])
    j = _joins(p)
    assert ("veeva_calls_export", "account_id", "prescriber_master", "prscrbr_id") in j
    assert ("veeva_calls_export", "product_detailed", "products", "brand_nm") in j
    assert ("rx_monthly", "prod_cd", "products", "prod_cd") in j
    assert ("rx_monthly", "plan_id", "plans", "plan_id") in j


def test_immunology_quirks(immunology):
    p = profile_dataset(immunology[0])
    assert any(n.startswith("wide format") for n in p.table("market_summary_wide").notes)
    assert all("market_summary_wide" not in (j.left, j.right) for j in p.joins)
    assert _roles(p, "prescriber_master")["state_cd"] == "dimension"
    assert _roles(p, "veeva_calls_export")["call_datetime"] == "time"
    assert p.table("veeva_calls_export").likely_kind == "fact"
    status = next(c for c in p.table("veeva_calls_export").columns if c.name == "call_status")
    assert set(status.sample_values) == {"Submitted", "Planned"}


def test_formulary_has_no_single_column_key(diabetes):
    """Formulary history is keyed by (plan, product, date range): no unique column, so no
    equality join INTO it is proposed. Using it needs a date-range join (a fallback-path case)."""
    p = profile_dataset(diabetes[0])
    assert all(j.right != "formulary_status" for j in p.joins)
