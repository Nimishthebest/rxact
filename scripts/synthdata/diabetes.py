"""Dataset 1: US Type 2 Diabetes market, exported as ONE multi-sheet workbook.

Style: fairly clean snake_case columns, weekly grain (weeks end Friday, like
IQVIA weekly data), Y/N flags. This is the "easy" dataset.

Payer story: Glucavex starts Non-Preferred with prior auth almost everywhere,
wins Preferred status on Summitline (Jan 2025), Northstar Commercial (Jul 2025)
and Northstar Medicare (Jan 2026), and is never covered by State Medicaid FFS.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd

from .market import FormularyStatus as FS
from .market import MarketConfig, ProductSpec, simulate_market, weekly_periods
from .payers import US_PLANS

CONFIG = MarketConfig(
    seed=42,
    n_hcps=300,
    periods=weekly_periods(date(2026, 6, 26), 104),
    period_kind="week",
    products=[
        ProductSpec("P001", "Glucavex", "Meridian Therapeutics", "GLP-1 RA", True, date(2023, 9, 1), 0.12, 0.22, 0.50, 0.45),
        ProductSpec("P002", "Normaglyn", "Halcyon Pharma", "GLP-1 RA", False, date(2019, 3, 15), 0.30, 0.30, 0.33, 0.18),
        ProductSpec("P003", "Sitrova", "Borealis Bio", "DPP-4 inhibitor", False, date(2014, 6, 1), 0.33, 0.24, 0.28, 0.12),
        ProductSpec("P004", "Dapravex", "Corvane Labs", "SGLT2 inhibitor", False, date(2017, 1, 20), 0.25, 0.24, 0.32, 0.16),
    ],
    regions={
        "Northeast": (["NY", "MA", "PA", "NJ"], 1.30),
        "Southeast": (["FL", "GA", "NC", "TN"], 1.05),
        "Midwest": (["IL", "OH", "MI", "MN"], 1.00),
        "South Central": (["TX", "OK", "LA", "AR"], 0.80),
        "West": (["CA", "WA", "AZ", "CO"], 0.95),
    },
    specialties={
        "Primary Care": (0.40, 1.0), "Internal Medicine": (0.25, 0.9), "Endocrinology": (0.15, 2.2),
        "Cardiology": (0.10, 0.5), "Nephrology": (0.10, 0.6),
    },
    plans=US_PLANS,
    formulary_default={
        "P001": FS("Non-Preferred", prior_auth=True),
        "P002": FS("Preferred", prior_auth=True),
        "P003": FS("Preferred", prior_auth=False),
        "P004": FS("Preferred", prior_auth=False),
    },
    formulary_changes=[
        ("PL02", "P001", date(2025, 1, 1), FS("Preferred", prior_auth=True)),
        ("PL01", "P001", date(2025, 7, 1), FS("Preferred", prior_auth=False)),
        ("PL05", "P001", date(2026, 1, 1), FS("Preferred", prior_auth=True)),
        ("PL08", "P001", date(2024, 1, 1), FS("Not Covered", prior_auth=False)),
        ("PL02", "P003", date(2025, 7, 1), FS("Non-Preferred", prior_auth=False)),
        ("PL06", "P004", date(2024, 1, 1), FS("Non-Preferred", prior_auth=True)),
    ],
    # channel: (probability, short days supply, long days supply, P(long))
    dispensing={"Retail": (0.80, 30, 90, 0.20), "Mail Order": (0.20, 30, 90, 0.75)},
    volume_per_decile=0.35,
    call_rate_target=0.55,
    call_rate_other=0.08,
)


def export(out_dir: Path) -> list[Path]:
    m = simulate_market(CONFIG)
    terr = m["territories"].assign(
        territory_id=lambda d: d.territory_id.map("T{:03d}".format),
        rep_id=lambda d: d.rep_id.map("R{:03d}".format))
    hcp = m["hcps"].assign(
        hcp_id=lambda d: d.hcp_id.map("H{:05d}".format),
        territory_id=lambda d: d.territory_id.map("T{:03d}".format),
        segment=lambda d: d.target.map({True: "Target", False: "Non-Target"}))
    prod = m["products"].assign(
        is_promoted_brand=lambda d: d.promoted.map({True: "Y", False: "N"}),
        therapeutic_area="Type 2 Diabetes")
    rx = m["rx"].rename(columns={"period": "week_ending_date"}).assign(
        hcp_id=lambda d: d.hcp_id.map("H{:05d}".format))
    calls = m["calls"].assign(
        call_id=lambda d: d.call_id.map("C{:06d}".format),
        rep_id=lambda d: d.rep_id.map("R{:03d}".format),
        hcp_id=lambda d: d.hcp_id.map("H{:05d}".format))
    plans = m["plans"].rename(columns={"channel": "payer_channel", "pbm": "pbm_name"})
    form = m["formulary"].rename(columns={"tier": "formulary_tier", "effective_from": "effective_start_date",
                                          "effective_to": "effective_end_date"}).assign(
        prior_auth_required=lambda d: d.prior_auth.map({True: "Y", False: "N"}))

    sheets = {
        "Rx_Weekly": rx[["week_ending_date", "hcp_id", "product_id", "plan_id", "dispensing_channel",
                         "trx", "nrx", "nbrx", "days_supply"]],
        "HCP_Master": hcp[["hcp_id", "npi", "specialty", "decile", "segment", "state", "territory_id"]],
        "Product_Master": prod[["product_id", "product_name", "manufacturer", "drug_class",
                                "is_promoted_brand", "launch_date", "therapeutic_area"]],
        "Territory_Alignment": terr[["territory_id", "territory_name", "district", "region", "rep_id", "rep_name"]],
        "Payer_Plans": plans[["plan_id", "plan_name", "payer_channel", "pbm_name", "covered_lives"]],
        # current rows have an EMPTY end date (a common convention)
        "Formulary_Status": form[["plan_id", "product_id", "formulary_tier", "prior_auth_required",
                                  "effective_start_date", "effective_end_date"]],
        "Call_Activity": calls[["call_id", "call_date", "rep_id", "hcp_id", "product_id", "call_type"]],
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "pharma_commercial.xlsx"
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        for name, df in sheets.items():
            df.to_excel(xw, sheet_name=name, index=False)
    for name, df in sheets.items():
        print(f"  {path.name} / {name:<20} {len(df):>7,} rows")
    return [path]
