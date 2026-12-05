"""Prospective cohort: record every newly created Solana pool we see.

Appends unseen tokens to data/registry.csv with their entry features.
Usage:  python scripts/snapshot_new_pools.py   (one snapshot)
"""
from __future__ import annotations

import csv
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from halflife.api import CoinGecko  # noqa: E402
from halflife.cohort import data_dir  # noqa: E402

REG = data_dir() / "registry.csv"
FIELDS = ["token", "pool", "dex", "name", "pool_created_at", "first_seen_at",
          "entry_fdv_usd", "entry_reserve_usd", "entry_h1_buys", "entry_h1_sells"]


def load_seen() -> set[str]:
    if not REG.exists():
        return set()
    with REG.open(newline="", encoding="utf-8") as f:
        return {r["token"] for r in csv.DictReader(f)}


def snapshot(cg: CoinGecko, seen: set[str], pages: int = 10) -> list[dict]:
    REG.parent.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    rows = []
    for page in range(1, pages + 1):
        data = cg.new_pools(page).get("data") or []
        if not data:
            break
        for p in data:
            a = p["attributes"]
            token = p["relationships"]["base_token"]["data"]["id"].split("_", 1)[1]
            if token in seen:
                continue
            seen.add(token)
            tx = (a.get("transactions") or {}).get("h1") or {}
            rows.append({
                "token": token, "pool": a["address"],
                "dex": p["relationships"]["dex"]["data"]["id"], "name": a.get("name"),
                "pool_created_at": a.get("pool_created_at"), "first_seen_at": now,
                "entry_fdv_usd": a.get("fdv_usd"), "entry_reserve_usd": a.get("reserve_in_usd"),
                "entry_h1_buys": tx.get("buys"), "entry_h1_sells": tx.get("sells"),
            })
    write_header = not REG.exists()
    with REG.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if write_header:
            w.writeheader()
        w.writerows(rows)
    return rows


if __name__ == "__main__":
    cg = CoinGecko()
    seen = load_seen()
    rows = snapshot(cg, seen)
    print(f"plan={cg.plan} calls={cg.calls} new_tokens={len(rows)} total={len(seen)}")
