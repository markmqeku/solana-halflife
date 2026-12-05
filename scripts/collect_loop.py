"""Run the live collector: snapshot new pools every few minutes and record
baseline risk features for a random sample of launchpad tokens.

Baseline features are measured at entry (within minutes of launch), as in a
prospective cohort study, so later outcomes can't leak into them.

Usage:  python scripts/collect_loop.py [--interval 360] [--once]
"""
from __future__ import annotations

import argparse
import csv
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
from halflife.api import CoinGecko  # noqa: E402
from halflife.cohort import data_dir, in_sample  # noqa: E402
from halflife.solana_rpc import mint_facts  # noqa: E402
from snapshot_new_pools import load_seen, snapshot  # noqa: E402

BASE = data_dir() / "baseline.csv"
FIELDS = ["token", "dex", "measured_at", "symbol", "cg_mint_authority", "cg_freeze_authority",
          "dev_holding_pct", "top10_pct", "holder_count", "graduation_pct", "has_socials",
          "rpc_ok", "mint_authority_live", "freeze_authority_live", "rpc_top1_share",
          "rpc_top10_share", "token_program"]


def baseline(cg: CoinGecko, token: str, dex: str) -> dict:
    a = ((cg.token_info(token).get("data") or {}).get("attributes")) or {}
    holders = a.get("holders") or {}
    dist = holders.get("distribution_percentage") or {}
    lp = a.get("launchpad_details") or {}
    socials = any(a.get(k) for k in ("websites", "twitter_handle", "telegram_handle", "discord_url"))
    row = {
        "token": token, "dex": dex,
        "measured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "symbol": a.get("symbol"), "cg_mint_authority": a.get("mint_authority"),
        "cg_freeze_authority": a.get("freeze_authority"),
        "dev_holding_pct": a.get("developer_holding_percentage"),
        "top10_pct": dist.get("top_10"), "holder_count": holders.get("count"),
        "graduation_pct": lp.get("graduation_percentage"), "has_socials": socials,
    }
    row.update({k: v for k, v in mint_facts(token).items() if k in FIELDS})
    return row


def run_once(cg: CoinGecko, seen: set[str]) -> str:
    rows = snapshot(cg, seen)
    picked = [r for r in rows if in_sample(r["token"], r["dex"])]
    out = []
    for r in picked:
        try:
            out.append(baseline(cg, r["token"], r["dex"]))
        except Exception as e:  # keep the loop alive; log and move on
            print(f"  baseline failed {r['token']}: {e}", flush=True)
    new_file = not BASE.exists()
    with BASE.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        if new_file:
            w.writeheader()
        w.writerows(out)
    return f"new={len(rows)} sampled={len(out)} total_seen={len(seen)} calls={cg.calls}"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--interval", type=int, default=360)
    ap.add_argument("--once", action="store_true")
    args = ap.parse_args()
    cg = CoinGecko()
    seen = load_seen()
    while True:
        t0 = time.monotonic()
        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        try:
            print(f"{stamp} {run_once(cg, seen)}", flush=True)
        except Exception as e:
            print(f"{stamp} snapshot failed: {e}", flush=True)
        if args.once:
            break
        time.sleep(max(30, args.interval - (time.monotonic() - t0)))


if __name__ == "__main__":
    main()
