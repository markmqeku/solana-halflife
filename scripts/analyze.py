"""Survival analysis of Solana launchpad tokens -> site/data.json

Outcome: a token "dies" at the end of its last active hour (an hour with at
least THRESHOLD USD traded), provided it then stays inactive for GAP_H hours
(default 24). Tokens active within GAP_H of the latest data are right-censored
at their last active hour (known alive until then). Tokens that never reach the
threshold die at launch ("stillborn"). The share of tokens that went quiet for
GAP_H and later traded again is reported as the rule's false-death rate.

Methods: weighted Kaplan-Meier (weights undo the per-launchpad sampling),
median survival ("half-life"), and a weighted Cox proportional-hazards model
on baseline features measured within minutes of launch. Sensitivity analysis
repeats the headline at USD 100 and USD 1,000 thresholds.

Usage:  python scripts/analyze.py
"""
from __future__ import annotations

import json
import math
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from lifelines import CoxPHFitter, KaplanMeierFitter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from halflife.cohort import LAUNCHPADS, data_dir, weight  # noqa: E402

DATA = data_dir()
OUT = Path(os.getenv("HALFLIFE_OUT", ROOT / "site" / "data.json"))
THRESHOLD = float(os.getenv("HALFLIFE_THRESHOLD", "500"))
SENSITIVITY = [100.0, 500.0, 1000.0]
GAP_H = float(os.getenv("HALFLIFE_GAP_H", "24"))
GRID_H = [0.25, 0.5, 1, 2, 3, 6, 12, 24, 48, 72, 96, 120, 168, 240]


def to_bool(x) -> float:
    if isinstance(x, str):
        return 1.0 if x.strip().lower() in ("true", "yes", "1") else 0.0
    return float(bool(x)) if pd.notna(x) else np.nan


def outcome(vol15: list, born: float, now: float, threshold: float) -> tuple[float, int, int]:
    """Return (duration_hours, event, resurrected) for one token.

    resurrected = 1 if the token went quiet for GAP_H or more and then traded
    again: the rate of false "deaths" our rule would have called.
    """
    hourly: dict[int, float] = {}
    for t, v in vol15:
        h = int((t - born) // 3600)
        if h >= 0:
            hourly[h] = hourly.get(h, 0.0) + v
    active = sorted(h for h, v in hourly.items() if v >= threshold)
    watched = (now - born) / 3600
    if not active:
        # never reached the bar: stillborn once watched for GAP_H, else censored at launch
        return (0.25, 1, 0) if watched >= GAP_H else (0.25, 0, 0)
    resurrected = int(any(b - a - 1 >= GAP_H for a, b in zip(active, active[1:])))
    last_end = active[-1] + 1.0  # end of last active hour
    return (last_end, int(watched - last_end >= GAP_H), resurrected)


def load(threshold: float) -> pd.DataFrame:
    reg = pd.read_csv(DATA / "registry.csv").drop_duplicates("token")
    base = pd.read_csv(DATA / "baseline.csv").drop_duplicates("token")
    df = base.merge(reg[["token", "pool_created_at", "entry_fdv_usd"]], on="token", how="inner")
    rows = []
    for _, r in df.iterrows():
        f = DATA / "activity" / f"{r.token}.json"
        if not f.exists():
            continue
        act = json.loads(f.read_text())
        born = pd.Timestamp(r.pool_created_at).timestamp()
        dur, ev, res = outcome(act["vol15"], born, act["fetched_at"], threshold)
        rows.append({"token": r.token, "duration_h": dur, "event": ev, "resurrected": res})
    out = df.merge(pd.DataFrame(rows), on="token", how="inner")
    out = out[out.dex.isin(LAUNCHPADS)].copy()
    out["w"] = out.dex.map(weight)
    return out


PLOT_H = [round(float(x), 3) for x in np.geomspace(0.25, 240, 90)]


def step_at(index: np.ndarray, values: np.ndarray, times: list[float]) -> list[float]:
    """Right-continuous step function lookup (value at the last jump <= t)."""
    pos = np.searchsorted(index, times, side="right") - 1
    return [round(float(values[max(p, 0)]), 4) for p in pos]


def km_curve(d: pd.DataFrame, label: str) -> dict | None:
    if len(d) < 15:
        return None
    km = KaplanMeierFitter().fit(d.duration_h, d.event, weights=d.w, label=label)
    idx = km.survival_function_.index.values
    s_all = km.survival_function_.iloc[:, 0].values
    ci = km.confidence_interval_survival_function_
    lo_all, hi_all = ci.iloc[:, 0].values, ci.iloc[:, 1].values
    horizon = float(d.duration_h.max())
    pt = [t for t in PLOT_H if t <= horizon] or PLOT_H[:1]
    med = km.median_survival_time_
    return {"label": label, "n": int(len(d)), "est_population": int(round(d.w.sum())),
            "horizon_h": round(horizon, 2),
            "deaths": int(d.event.sum()),
            "median_h": None if not np.isfinite(med) else round(float(med), 2),
            "t": GRID_H, "s": step_at(idx, s_all, GRID_H),
            "pt": pt, "ps": step_at(idx, s_all, pt),
            "plo": step_at(idx, lo_all, pt), "phi": step_at(idx, hi_all, pt)}


def covariates(d: pd.DataFrame) -> pd.DataFrame:
    X = pd.DataFrame(index=d.index)
    X["mint_authority_live"] = d.mint_authority_live.map(to_bool)
    X["freeze_authority_live"] = d.freeze_authority_live.map(to_bool)
    X["bonding_progress"] = pd.to_numeric(d.graduation_pct, errors="coerce").fillna(100).clip(0, 100) / 100
    X["dev_holds"] = (pd.to_numeric(d.dev_holding_pct, errors="coerce").fillna(0) > 0).astype(float)
    X["has_socials"] = d.has_socials.map(to_bool)
    X["log10_entry_fdv"] = np.log10(pd.to_numeric(d.entry_fdv_usd, errors="coerce").clip(lower=1))
    for dex in LAUNCHPADS:
        if dex != "pump-fun":
            X[f"lp_{dex}"] = (d.dex == dex).astype(float)
    return X


LABELS = {
    "mint_authority_live": "Mint authority still live",
    "freeze_authority_live": "Freeze authority still live",
    "bonding_progress": "Bonding curve 100% filled at entry (vs 0%)",
    "dev_holds": "Developer still holds tokens",
    "has_socials": "Has website or socials",
    "log10_entry_fdv": "10x higher value at entry",
    "lp_meteora-dbc": "Meteora DBC (vs Pump.fun)",
    "lp_raydium-launchlab": "Raydium LaunchLab (vs Pump.fun)",
}


def cox(d: pd.DataFrame) -> dict | None:
    X = covariates(d)
    X = X.loc[:, X.nunique(dropna=True) > 1]
    data = pd.concat([X, d[["duration_h", "event", "w"]]], axis=1).dropna()
    if len(data) < 50 or data.event.sum() < 20:
        return None
    means = X.loc[data.index].mean()
    cph = CoxPHFitter(penalizer=0.01)
    cph.fit(data, duration_col="duration_h", event_col="event", weights_col="w", robust=True)
    s = cph.summary
    rows = [{"key": k, "label": LABELS.get(k, k), "hr": round(float(s.loc[k, "exp(coef)"]), 3),
             "lo": round(float(s.loc[k, "exp(coef) lower 95%"]), 3),
             "hi": round(float(s.loc[k, "exp(coef) upper 95%"]), 3),
             "p": float(s.loc[k, "p"])} for k in s.index]
    bsf = cph.baseline_survival_
    base_s = np.interp(GRID_H, bsf.index.values, bsf.iloc[:, 0].values)
    return {"n": int(len(data)), "events": int(data.event.sum()),
            "concordance": round(float(cph.concordance_index_), 3), "rows": rows,
            "model": {"beta": {k: float(cph.params_[k]) for k in cph.params_.index},
                      "means": {k: float(means[k]) for k in cph.params_.index},
                      "t": GRID_H, "baseline_s": [round(float(x), 5) for x in base_s]}}


def predict(model: dict, x: dict) -> list[float]:
    """Survival curve S(t|x) = S0(t) ** exp(beta . (x - mean))."""
    lp = sum(b * ((x.get(k) if x.get(k) is not None and not pd.isna(x.get(k)) else model["means"][k])
                  - model["means"][k]) for k, b in model["beta"].items())
    return [float(s) ** math.exp(lp) for s in model["baseline_s"]]


def recent(d: pd.DataFrame, cox_res: dict | None, pred_h: float, n: int = 40) -> list[dict]:
    X = covariates(d)
    rows = []
    for i in d.sort_values("pool_created_at", ascending=False).head(n).index:
        r = d.loc[i]
        never = r.event == 1 and r.duration_h <= 0.25
        status = "never active" if never else "dead" if r.event == 1 else "alive"
        p = None
        if cox_res:
            p = round(predict(cox_res["model"], X.loc[i].to_dict())[GRID_H.index(pred_h)], 3)
        rows.append({"symbol": str(r.symbol)[:16] if pd.notna(r.symbol) else "?",
                     "token": r.token, "launchpad": LAUNCHPADS[r.dex],
                     "born": r.pool_created_at, "status": status,
                     "lived_h": None if never else round(float(r.duration_h), 2), "p": p})
    return rows


def at(curve: dict | None, hours: float) -> float | None:
    if not curve or hours > curve["horizon_h"]:
        return None  # not yet observed: never extrapolate
    return curve["s"][curve["t"].index(hours)]


def count_rows(name: str, launchpads_only: bool = False) -> int:
    p = DATA / name
    if not p.exists():
        return 0
    rows = pd.read_csv(p, usecols=["dex"])
    return int(rows.dex.isin(list(LAUNCHPADS)).sum() if launchpads_only else len(rows))


def main() -> None:
    d = load(THRESHOLD)
    overall = km_curve(d, "All launchpad tokens")
    by_lp = [c for c in (km_curve(d[d.dex == k], v) for k, v in LAUNCHPADS.items()) if c]
    X = covariates(d)
    flags = []
    for col, yes, no in [("mint_authority_live", "Mint authority live", "Mint authority revoked"),
                         ("has_socials", "Has socials", "No socials"),
                         ("dev_holds", "Dev still holds", "Dev holds nothing")]:
        pair = [km_curve(d[X[col] == 1], yes), km_curve(d[X[col] == 0], no)]
        if all(pair):
            flags.append({"key": col, "curves": pair})
    prog = X["bonding_progress"]
    early = [km_curve(d[prog >= 0.5], "Curve 50%+ filled at entry"),
             km_curve(d[prog < 0.5], "Curve under 50% at entry")]
    if all(early):
        flags.append({"key": "bonding_progress", "curves": early})
    sens = []
    for th in SENSITIVITY:
        c = km_curve(load(th), f"${th:,.0f}/hour")
        if c:
            sens.append({"threshold": th, "median_h": c["median_h"], "s1": at(c, 1), "s24": at(c, 24), "s168": at(c, 168)})
    born = pd.to_datetime(d.pool_created_at)
    cox_res = cox(d)
    pred_h = 24 if (overall or {}).get("horizon_h", 0) >= 24 else 1  # never beyond what was observed
    out = {
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="minutes"),
        "threshold_usd": THRESHOLD, "gap_h": GAP_H,
        "cohort": {"tokens_followed": int(len(d)), "est_launches": int(round(d.w.sum())),
                   "sampled": count_rows("baseline.csv"),
                   "launches_recorded": count_rows("registry.csv", launchpads_only=True),
                   "from": born.min().isoformat() if len(d) else None,
                   "to": born.max().isoformat() if len(d) else None,
                   "stillborn_share": round(float(((d.duration_h <= 0.25) & (d.event == 1)).mul(d.w).sum()
                                                  / d.w.sum()), 4) if len(d) else None,
                   "false_death_share": round(float((d.resurrected * d.w).sum() / d.w.sum()), 4)
                   if len(d) else None},
        "headline": {"median_h": overall["median_h"] if overall else None,
                     "s1": at(overall, 1), "s24": at(overall, 24), "s72": at(overall, 72),
                     "s168": at(overall, 168)},
        "overall": overall, "by_launchpad": by_lp, "flags": flags,
        "cox": cox_res, "sensitivity": sens, "recent_pred_h": pred_h,
        "recent": recent(d, cox_res, pred_h),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=1, default=lambda o: None if isinstance(o, float) and math.isnan(o) else o))
    print(json.dumps(out["cohort"]), json.dumps(out["headline"]))


if __name__ == "__main__":
    main()
