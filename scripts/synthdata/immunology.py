"""Dataset 2: US immunology (biologics) market, exported as SEVERAL files.

This is the deliberately messy dataset. Same kind of market as dataset 1, but it
looks like it came from four different source systems:

  rx_monthly_immunology.xlsx   syndicated Rx data, MONTHLY grain, cryptic UPPER_SNAKE names,
                               pharmacy channel as codes (SPEC/RETL/MAIL)
                               + a second sheet in WIDE format (one column per month)
  payer_formulary.xlsx         plan master (book-of-business codes, lives in thousands) and
                               formulary history (tier descriptions, 1/0 flags, 2099-12-31 = current)
  prescriber_master.csv        CRM extract: specialty CODES, decile BANDS, TRUE/FALSE flag
  product_ref.xlsx             reference table: 1/0 own-brand indicator
  geo_alignment.xlsx           territory alignment with different naming
  veeva_calls_export.csv       CRM call export: datetime with time, product as BRAND NAME
                               (not code), and Planned calls mixed in with Submitted ones

Every quirk is something the semantic layer must handle, e.g. "calls" must only
count Call_Status = 'Submitted', and calls join to products by name.

Payer story: Dermavio launches Non-Preferred with PA + step therapy, becomes
Preferred on Northstar Commercial (Apr 2025, same date Arthemab loses Preferred
there), Summitline (Oct 2025) and Silverline Part D (Jan 2026).
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from .market import FormularyStatus as FS
from .market import MarketConfig, ProductSpec, monthly_periods, simulate_market
from .payers import US_PLANS

SPEC_CODES = {"Dermatology": "DERM", "Rheumatology": "RHEU", "Gastroenterology": "GAST",
              "Primary Care": "PCP", "Allergy/Immunology": "ALIM"}

CONFIG = MarketConfig(
    seed=7,
    n_hcps=450,
    periods=monthly_periods(date(2026, 6, 1), 24),
    period_kind="month",
    products=[
        ProductSpec("IMX01", "Dermavio", "Meridian Therapeutics", "IL-23 inhibitor", True, date(2024, 3, 1), 0.08, 0.21, 0.40, 0.50),
        ProductSpec("IMX02", "Kelostra", "Halden Biologics", "IL-17 inhibitor", False, date(2018, 5, 1), 0.25, 0.24, 0.22, 0.20),
        ProductSpec("IMX03", "Arthemab", "Northvale Pharma", "TNF inhibitor", False, date(2009, 9, 1), 0.45, 0.31, 0.15, 0.12),
        ProductSpec("IMX04", "Tofirex", "Sabre Life Sciences", "JAK inhibitor", False, date(2020, 1, 15), 0.22, 0.24, 0.25, 0.22),
    ],
    regions={
        "East": (["NY", "MA", "PA", "NJ"], 1.20),
        "Central": (["IL", "OH", "MI", "MN"], 1.00),
        "South": (["TX", "FL", "GA", "NC"], 0.85),
        "West": (["CA", "WA", "AZ", "CO"], 1.10),
    },
    specialties={
        "Dermatology": (0.35, 2.0), "Rheumatology": (0.30, 2.2), "Gastroenterology": (0.15, 1.2),
        "Primary Care": (0.15, 0.3), "Allergy/Immunology": (0.05, 0.8),
    },
    plans=US_PLANS,
    formulary_default={
        "IMX01": FS("Non-Preferred", prior_auth=True, step_therapy=True),
        "IMX02": FS("Preferred", prior_auth=True, step_therapy=True),
        "IMX03": FS("Preferred", prior_auth=True, step_therapy=False),
        "IMX04": FS("Non-Preferred", prior_auth=True, step_therapy=True),
    },
    formulary_changes=[
        ("PL01", "IMX01", date(2025, 4, 1), FS("Preferred", prior_auth=True, step_therapy=False)),
        ("PL01", "IMX03", date(2025, 4, 1), FS("Non-Preferred", prior_auth=True, step_therapy=True)),
        ("PL02", "IMX01", date(2025, 10, 1), FS("Preferred", prior_auth=True, step_therapy=False)),
        ("PL06", "IMX01", date(2026, 1, 1), FS("Preferred", prior_auth=True, step_therapy=True)),
        ("PL03", "IMX04", date(2024, 1, 1), FS("Preferred", prior_auth=True, step_therapy=False)),
        ("PL08", "IMX02", date(2024, 1, 1), FS("Not Covered", prior_auth=False)),
    ],
    # biologics mostly go through specialty pharmacy; 28-day vs 84-day fills
    dispensing={"SPEC": (0.85, 28, 84, 0.20), "RETL": (0.10, 28, 84, 0.05), "MAIL": (0.05, 28, 84, 0.60)},
    volume_per_decile=0.6,
    call_rate_target=1.6,
    call_rate_other=0.25,
    call_lift=0.05,
    call_lag=2,
    call_types={"F2F": 0.55, "Remote": 0.30, "Email": 0.15},
)


def _decile_band(d: int) -> str:
    return "D1-D3" if d <= 3 else ("D4-D7" if d <= 7 else "D8-D10")


def export(out_dir: Path) -> list[Path]:
    m = simulate_market(CONFIG)
    rng = np.random.default_rng(CONFIG.seed + 1)
    out_dir.mkdir(parents=True, exist_ok=True)
    region_code = {"East": "E", "Central": "C", "South": "S", "West": "W"}
    terr_code = {r.territory_id: f"T-{region_code[r.region]}-{r.territory_id:02d}"
                 for r in m["territories"].itertuples()}
    prs_id = lambda i: f"PR-{i:06d}"  # noqa: E731
    name_of = dict(zip(m["products"].product_id, m["products"].product_name))
    plan_code = lambda pid: f"PLN{int(pid[2:]):04d}"  # noqa: E731  PL01 -> PLN0001
    paths = []

    # 1. Syndicated Rx: long monthly sheet + wide national summary sheet
    rx = pd.DataFrame({
        "DATA_MONTH": m["rx"]["period"],
        "PRSCRBR_ID": m["rx"]["hcp_id"].map(prs_id),
        "PROD_CD": m["rx"]["product_id"],
        "PLAN_ID": m["rx"]["plan_id"].map(plan_code),
        "PHARM_CHNL": m["rx"]["dispensing_channel"],
        "TRX_QTY": m["rx"]["trx"], "NRX_QTY": m["rx"]["nrx"], "NBRX_QTY": m["rx"]["nbrx"],
        "DAYS_SUPPLY_QTY": m["rx"]["days_supply"],
    })
    wide = (m["rx"].assign(BRAND=m["rx"]["product_id"].map(name_of),
                           MONTH=pd.to_datetime(m["rx"]["period"]).dt.strftime("%b-%Y"))
            .pivot_table(index="BRAND", columns="MONTH", values="trx", aggfunc="sum", sort=False)
            .reindex(columns=[pd.Timestamp(p).strftime("%b-%Y") for p in CONFIG.periods])
            .fillna(0).astype(int).reset_index())
    p = out_dir / "rx_monthly_immunology.xlsx"
    with pd.ExcelWriter(p, engine="openpyxl") as xw:
        rx.to_excel(xw, sheet_name="Rx_Monthly", index=False)
        wide.to_excel(xw, sheet_name="Market_Summary_Wide", index=False)
    paths.append(p)
    print(f"  {p.name} / Rx_Monthly            {len(rx):>7,} rows")
    print(f"  {p.name} / Market_Summary_Wide   {len(wide):>7,} rows x {wide.shape[1] - 1} month columns")

    # 2. Prescriber master (CSV)
    h = m["hcps"]
    prescribers = pd.DataFrame({
        "PRSCRBR_ID": h["hcp_id"].map(prs_id),
        "NPI_NUM": h["npi"],
        "PRSCRBR_SPCLTY": h["specialty"].map(SPEC_CODES),
        "DECILE_GRP": h["decile"].map(_decile_band),
        "TARGET_FLG": h["target"].map({True: "TRUE", False: "FALSE"}),
        "STATE_CD": h["state"],
        "TERR_CD": h["territory_id"].map(terr_code),
    })
    p = out_dir / "prescriber_master.csv"
    prescribers.to_csv(p, index=False)
    paths.append(p)
    print(f"  {p.name:<38} {len(prescribers):>7,} rows")

    # 3. Product reference
    pr = m["products"]
    product_ref = pd.DataFrame({
        "PROD_CD": pr["product_id"], "BRAND_NM": pr["product_name"], "MFR_NM": pr["manufacturer"],
        "MOA": pr["drug_class"], "OWN_BRAND_IND": pr["promoted"].astype(int),
        "LAUNCH_DT": pr["launch_date"], "TA_DESC": "Immunology",
    })
    p = out_dir / "product_ref.xlsx"
    product_ref.to_excel(p, sheet_name="Products", index=False)
    paths.append(p)
    print(f"  {p.name:<38} {len(product_ref):>7,} rows")

    # 3b. Payer plans + formulary history (two sheets, codes and 1/0 flags)
    bob = {"Commercial": "COMM", "Medicare Part D": "MCARE", "Medicaid": "MCAID", "Cash": "CASH"}
    tier_desc = {"Preferred": "Tier 2 - Preferred Brand", "Non-Preferred": "Tier 3 - Non-Preferred Brand",
                 "Not Covered": "Excluded"}
    pl = m["plans"]
    plans = pd.DataFrame({
        "PLAN_ID": pl["plan_id"].map(plan_code), "PLAN_NM": pl["plan_name"],
        "BOOK_OF_BUSINESS": pl["channel"].map(bob), "PBM_NM": pl["pbm"],
        "LIVES_K": (pl["covered_lives"] / 1000).round().astype(int),
    })
    f = m["formulary"]
    formulary = pd.DataFrame({
        "PLAN_ID": f["plan_id"].map(plan_code), "PROD_CD": f["product_id"],
        "TIER_DESC": f["tier"].map(tier_desc),
        "PA_FLG": f["prior_auth"].astype(int), "STEP_FLG": f["step_therapy"].astype(int),
        "EFF_FROM_DT": f["effective_from"],
        "EFF_TO_DT": f["effective_to"].map(lambda d: d if d is not None and not pd.isna(d) else date(2099, 12, 31)),
    })
    p = out_dir / "payer_formulary.xlsx"
    with pd.ExcelWriter(p, engine="openpyxl") as xw:
        plans.to_excel(xw, sheet_name="Plans", index=False)
        formulary.to_excel(xw, sheet_name="Formulary", index=False)
    paths.append(p)
    print(f"  {p.name} / Plans                {len(plans):>7,} rows")
    print(f"  {p.name} / Formulary            {len(formulary):>7,} rows")

    # 4. Geography alignment
    t = m["territories"]
    geo = pd.DataFrame({
        "TERR_CD": t["territory_id"].map(terr_code), "TERR_NM": t["territory_name"],
        "AREA": t["district"], "NATION_REGION": t["region"],
        "REP_ID": t["rep_id"].map("EMP{:04d}".format), "REP_FULL_NM": t["rep_name"],
    })
    p = out_dir / "geo_alignment.xlsx"
    geo.to_excel(p, sheet_name="Alignment", index=False)
    paths.append(p)
    print(f"  {p.name:<38} {len(geo):>7,} rows")

    # 5. Veeva-style call export: datetime, brand NAME, ~12% Planned (not yet happened)
    c = m["calls"]
    status = np.where(rng.random(len(c)) < 0.12, "Planned", "Submitted")
    calls = pd.DataFrame({
        "Call_Id": c["call_id"].map("a0X{:07d}".format),
        "Call_Datetime": [datetime(d.year, d.month, d.day, hh, mm)
                          for d, hh, mm in zip(c["call_date"], c["call_hour"], c["call_minute"])],
        "Owner_Id": c["rep_id"].map("EMP{:04d}".format),
        "Account_Id": c["hcp_id"].map(prs_id),
        "Product_Detailed": c["product_id"].map(name_of),
        "Call_Channel": c["call_type"],
        "Call_Status": status,
    })
    p = out_dir / "veeva_calls_export.csv"
    calls.to_csv(p, index=False)
    paths.append(p)
    print(f"  {p.name:<38} {len(calls):>7,} rows  ({(status == 'Planned').sum()} Planned)")
    return paths
