"""Shared market simulator for the synthetic datasets (DEV-TIME ONLY, not part of the app).

simulate_market() produces a fictional US pharma market in a *standard internal
shape* (clean names). Each dataset module then exports it in its own "client
style": different file layout, column names, codes and quirks. All datasets get
realistic, consistent signals but look different on the outside, which is
exactly what the semantic layer has to cope with.

How a prescription row is generated (per HCP, per period):
  1. total volume      ~ Poisson(volume_per_decile x decile x specialty multiplier x seasonality)
  2. split by plan     ~ Multinomial(HCP's payer mix, weighted by each plan's covered lives)
  3. split by product  ~ Multinomial(product share x formulary multiplier for THAT plan at THAT time)
  4. NRx, NBRx         ~ Binomial thinning of TRx (launch brands skew new / new-to-brand)
  5. dispensing channel + days supply drawn per row

Signals built in (so questions have real answers to find):
- the promoted brand grows share; one competitor erodes
- share varies by region
- volume scales with HCP decile and specialty
- rep calls lift the promoted brand with a short lag
- formulary status matters: when the promoted brand becomes Preferred on a plan,
  its share on that plan rises from that date
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

import numpy as np
import pandas as pd

REP_FIRST = ["Ava", "Liam", "Maya", "Noah", "Priya", "Ethan", "Zoe", "Arjun", "Chloe", "Lucas",
             "Nina", "Omar", "Grace", "Ravi", "Ella", "Mateo", "Isla", "Kabir", "Leah", "Sam",
             "Tara", "Dev", "Iris", "Jonah"]
REP_LAST = ["Carter", "Nguyen", "Patel", "Brooks", "Reyes", "Kim", "Shah", "Foster", "Mendez",
            "Hughes", "Iyer", "Lopez", "Walsh", "Bennett", "Rao", "Cole", "Diaz", "Grant", "Mehta",
            "Price", "Okafor", "Sato", "Varga", "Lund"]

FORMULARY_START = date(2024, 1, 1)
TIER_MULT = {"Preferred": 1.25, "Non-Preferred": 0.75, "Not Covered": 0.15}
PA_MULT, STEP_MULT = 0.85, 0.90


@dataclass
class ProductSpec:
    product_id: str
    name: str
    manufacturer: str
    drug_class: str
    promoted: bool
    launch_date: date
    share_start: float
    share_end: float
    p_new: float     # share of TRx that are new prescriptions
    p_nbrx: float    # share of NRx that are new-to-brand


@dataclass
class PlanSpec:
    plan_id: str
    name: str
    channel: str              # book of business: Commercial / Medicare Part D / Medicaid / Cash
    pbm: str | None
    covered_lives: int


@dataclass
class FormularyStatus:
    tier: str                 # Preferred / Non-Preferred / Not Covered
    prior_auth: bool
    step_therapy: bool = False


@dataclass
class MarketConfig:
    seed: int
    n_hcps: int
    periods: list[date]
    period_kind: str                              # "week" or "month"
    products: list[ProductSpec]
    regions: dict[str, tuple[list[str], float]]   # region -> (states, promoted-brand share multiplier)
    specialties: dict[str, tuple[float, float]]   # specialty -> (population weight, volume multiplier)
    plans: list[PlanSpec]
    formulary_default: dict[str, FormularyStatus]                     # product_id -> status on every plan
    formulary_changes: list[tuple[str, str, date, FormularyStatus]]   # (plan_id, product_id, from, status)
    dispensing: dict[str, tuple[float, int, int, float]]  # channel -> (prob, short days, long days, p_long)
    volume_per_decile: float                      # TRx per period per decile point (all products)
    call_rate_target: float                       # calls per HCP per period, target segment
    call_rate_other: float
    call_lift: float = 0.08                       # promoted-share lift per call in the lag window
    call_lag: int = 4                             # periods in the rolling call window
    call_types: dict[str, float] = field(default_factory=lambda: {"In-Person": 0.6, "Virtual": 0.3, "Lunch & Learn": 0.1})
    no_formulary_channels: tuple[str, ...] = ("Cash",)
    districts_per_region: int = 2


def weekly_periods(last_friday: date, n: int) -> list[date]:
    return [last_friday - timedelta(weeks=n - 1 - k) for k in range(n)]


def monthly_periods(last_month_start: date, n: int) -> list[date]:
    ts = pd.date_range(end=pd.Timestamp(last_month_start), periods=n, freq="MS")
    return [d.date() for d in ts]


def build_formulary(cfg: MarketConfig) -> pd.DataFrame:
    """One row per (plan, product, status period): an SCD-2 style history with from/to dates."""
    rows = []
    for plan in cfg.plans:
        if plan.channel in cfg.no_formulary_channels:
            continue
        for p in cfg.products:
            by_date = {FORMULARY_START: cfg.formulary_default[p.product_id]}
            by_date.update({d: s for pl, pr, d, s in cfg.formulary_changes   # a change dated at the start
                            if pl == plan.plan_id and pr == p.product_id})   # replaces the default
            timeline = sorted(by_date.items())
            for i, (start, st) in enumerate(timeline):
                end = timeline[i + 1][0] - timedelta(days=1) if i + 1 < len(timeline) else None
                rows.append({"plan_id": plan.plan_id, "product_id": p.product_id, "tier": st.tier,
                             "prior_auth": st.prior_auth, "step_therapy": st.step_therapy,
                             "effective_from": start, "effective_to": end})
    return pd.DataFrame(rows)


def _formulary_multiplier(cfg: MarketConfig, formulary: pd.DataFrame) -> np.ndarray:
    """f[t, plan, product]: how formulary status scales a product's share on a plan at time t."""
    n_t, n_pl, n_p = len(cfg.periods), len(cfg.plans), len(cfg.products)
    f = np.ones((n_t, n_pl, n_p))
    plan_idx = {p.plan_id: i for i, p in enumerate(cfg.plans)}
    prod_idx = {p.product_id: i for i, p in enumerate(cfg.products)}
    for r in formulary.itertuples():
        mult = TIER_MULT[r.tier] * (PA_MULT if r.prior_auth else 1) * (STEP_MULT if r.step_therapy else 1)
        active = np.array([r.effective_from <= d and (r.effective_to is None or d <= r.effective_to)
                           for d in cfg.periods])
        f[active, plan_idx[r.plan_id], prod_idx[r.product_id]] = mult
    return f


def simulate_market(cfg: MarketConfig) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(cfg.seed)
    n_t, n_p, n_pl = len(cfg.periods), len(cfg.products), len(cfg.plans)

    # ---- territories: one per state, one rep each ----
    terr_rows, i = [], 0
    for region, (states, _) in cfg.regions.items():
        for j, state in enumerate(states):
            i += 1
            d = j * cfg.districts_per_region // len(states)
            terr_rows.append({
                "territory_id": i, "region": region, "state": state,
                "district": f"{region} {chr(65 + d)}",
                "territory_name": f"{region} - {state}",
                "rep_id": i, "rep_name": f"{REP_FIRST[(i - 1) % 24]} {REP_LAST[(i * 7) % 24]}",
            })
    territories = pd.DataFrame(terr_rows)

    # ---- HCPs ----
    spec_names = list(cfg.specialties)
    w = np.array([cfg.specialties[s][0] for s in spec_names])
    specialty = rng.choice(spec_names, size=cfg.n_hcps, p=w / w.sum())
    decile_p = np.array([18, 15, 13, 11, 10, 9, 8, 7, 5, 4], dtype=float)
    decile = rng.choice(np.arange(1, 11), size=cfg.n_hcps, p=decile_p / decile_p.sum())
    terr_idx = rng.integers(0, len(territories), size=cfg.n_hcps)
    npis = rng.permutation(np.unique(rng.integers(9_100_000_000, 9_999_999_999, size=cfg.n_hcps * 2)))
    hcps = pd.DataFrame({
        "hcp_id": np.arange(1, cfg.n_hcps + 1),
        "npi": npis[:cfg.n_hcps].astype(str),   # fake: real NPIs never start with 9
        "specialty": specialty,
        "decile": decile,
        "target": decile >= 6,
        "state": territories["state"].to_numpy()[terr_idx],
        "territory_id": territories["territory_id"].to_numpy()[terr_idx],
    })

    # ---- calls (promoted brand only) ----
    promoted_idx = next(k for k, p in enumerate(cfg.products) if p.promoted)
    rate = np.where(hcps["target"].to_numpy(), cfg.call_rate_target, cfg.call_rate_other)
    call_counts = rng.poisson(rate[:, None], size=(cfg.n_hcps, n_t))
    rep_of_terr = territories.set_index("territory_id")["rep_id"]
    ctypes, cprobs = list(cfg.call_types), np.array(list(cfg.call_types.values()))
    span = 5 if cfg.period_kind == "week" else 27
    call_rows, call_no = [], 0
    for h, t in zip(*np.nonzero(call_counts)):
        for _ in range(call_counts[h, t]):
            call_no += 1
            offset = int(rng.integers(0, span))
            day = cfg.periods[t] - timedelta(days=offset) if cfg.period_kind == "week" \
                else cfg.periods[t] + timedelta(days=offset)
            call_rows.append({
                "call_id": call_no, "call_date": day,
                "call_hour": int(rng.integers(8, 18)), "call_minute": int(rng.choice([0, 15, 30, 45])),
                "rep_id": rep_of_terr[hcps.at[h, "territory_id"]],
                "hcp_id": hcps.at[h, "hcp_id"],
                "product_id": cfg.products[promoted_idx].product_id,
                "call_type": rng.choice(ctypes, p=cprobs),
            })
    calls = pd.DataFrame(call_rows).sort_values(["call_date", "call_id"], ignore_index=True)

    # ---- product share per HCP x product x period (before payer effects) ----
    tt = np.linspace(0, 1, n_t)
    base_share = np.vstack([p.share_start + (p.share_end - p.share_start) * tt for p in cfg.products])
    region_of = territories.set_index("territory_id")["region"]
    region_mult = np.array([cfg.regions[region_of[t]][1] for t in hcps["territory_id"]])
    spec_mult = np.array([cfg.specialties[s][1] for s in hcps["specialty"]])
    pref = rng.dirichlet(np.full(n_p, 2.0), size=cfg.n_hcps) * n_p
    share = base_share[None, :, :] * pref[:, :, None]                       # (H, K, T)
    share[:, promoted_idx, :] *= region_mult[:, None]
    rolling = np.apply_along_axis(
        lambda x: np.convolve(x, np.ones(cfg.call_lag), mode="full")[:n_t], 1, call_counts)
    share[:, promoted_idx, :] *= 1 + cfg.call_lift * rolling
    for k, p in enumerate(cfg.products):                                     # nothing before launch
        share[:, k, :] *= np.array([d >= p.launch_date for d in cfg.periods])[None, :]

    # ---- 1. total volume, 2. split by plan ----
    cycle = 52 if cfg.period_kind == "week" else 12
    seasonal = 1 + 0.06 * np.sin(2 * np.pi * np.arange(n_t) / cycle)
    volume = cfg.volume_per_decile * hcps["decile"].to_numpy() * spec_mult
    total = rng.poisson(volume[:, None] * seasonal[None, :])                  # (H, T)
    lives = np.array([p.covered_lives for p in cfg.plans], dtype=float)
    plan_mix = rng.dirichlet(lives / lives.sum() * 30, size=cfg.n_hcps)       # each HCP's payer mix
    by_plan = rng.multinomial(total, plan_mix[:, None, :])                    # (H, T, P)

    # ---- 3. split by product, with formulary status of that plan at that time ----
    formulary = build_formulary(cfg)
    fmult = _formulary_multiplier(cfg, formulary)                             # (T, P, K)
    probs = share.transpose(0, 2, 1)[:, :, None, :] * fmult[None, :, :, :]    # (H, T, P, K)
    probs /= probs.sum(axis=-1, keepdims=True)
    trx = rng.multinomial(by_plan, probs)                                     # (H, T, P, K)

    # ---- 4. NRx / NBRx ----
    p_new = np.array([p.p_new for p in cfg.products])
    p_nb = np.array([p.p_nbrx for p in cfg.products])
    nrx = rng.binomial(trx, np.broadcast_to(p_new, trx.shape))
    nbrx = rng.binomial(nrx, np.broadcast_to(p_nb, trx.shape))

    # ---- 5. rows, dispensing channel, days supply ----
    hi, ti, pi, ki = np.nonzero(trx)
    t_vals = trx[hi, ti, pi, ki]
    ch_names = list(cfg.dispensing)
    ch_p = np.array([cfg.dispensing[c][0] for c in ch_names])
    ch = rng.choice(len(ch_names), size=len(hi), p=ch_p / ch_p.sum())
    short = np.array([cfg.dispensing[c][1] for c in ch_names])[ch]
    long_ = np.array([cfg.dispensing[c][2] for c in ch_names])[ch]
    p_long = np.array([cfg.dispensing[c][3] for c in ch_names])[ch]
    n_long = rng.binomial(t_vals, p_long)
    rx = pd.DataFrame({
        "period": np.array(cfg.periods, dtype="datetime64[D]")[ti],
        "hcp_id": hcps["hcp_id"].to_numpy()[hi],
        "product_id": np.array([p.product_id for p in cfg.products])[ki],
        "plan_id": np.array([p.plan_id for p in cfg.plans])[pi],
        "dispensing_channel": np.array(ch_names)[ch],
        "trx": t_vals, "nrx": nrx[hi, ti, pi, ki], "nbrx": nbrx[hi, ti, pi, ki],
        "days_supply": (t_vals - n_long) * short + n_long * long_,
    })
    rx["period"] = pd.to_datetime(rx["period"]).dt.date
    rx = rx.sort_values(["period", "hcp_id", "product_id", "plan_id"], ignore_index=True)

    products = pd.DataFrame([{
        "product_id": p.product_id, "product_name": p.name, "manufacturer": p.manufacturer,
        "drug_class": p.drug_class, "promoted": p.promoted, "launch_date": p.launch_date,
    } for p in cfg.products])
    plans = pd.DataFrame([{
        "plan_id": p.plan_id, "plan_name": p.name, "channel": p.channel, "pbm": p.pbm,
        "covered_lives": p.covered_lives,
    } for p in cfg.plans])

    return {"territories": territories, "hcps": hcps, "products": products, "plans": plans,
            "formulary": formulary, "rx": rx, "calls": calls}
