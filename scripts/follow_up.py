"""Follow every sampled token from launch and record when it stopped trading.

For each token in data/baseline.csv we pull 15-minute trading volume for its
launch pool and, if it graduated from the bonding curve, its migrated pool too
(or token-level OHLCV across all pools when an Analyst key is set). The raw
activity is cached in data/activity/<token>.json so re-runs only refresh what
is still alive.

Usage:  python scripts/follow_up.py [--max 0] [--minutes 0]
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from halflife.api import CoinGecko  # noqa: E402
from halflife.cohort import data_dir  # noqa: E402

DATA = data_dir()
ACT = DATA / "activity"
GAP_H = float(os.getenv("HALFLIFE_GAP_H", 24))  # same death gap as the analysis
FIRST_H = GAP_H + 2   # first look once a launch-hour death can be confirmed
RECHECK_H = 74        # one late look at confirmed deaths (resurrection check)
MAX_AGE_H = 250       # 1000 x 15-minute candles: the whole history fits one call


def due_at(cached: dict | None, born: float) -> float | None:
    """When a token next needs a look (epoch seconds), or None when it is final.

    Pool OHLCV returns the full history in one call, so tokens are not polled
    every cycle: one look after the death gap, one late resurrection check for
    the dead, and a slowing schedule (every half of its age) for the living.
    """
    if cached is None:
        return born + FIRST_H * 3600
    fa = cached["fetched_at"]
    age_f = (fa - born) / 3600
    if age_f >= MAX_AGE_H:
        return None
    last = max((t + 900 for t, v in cached["vol15"] if v > 0), default=born)
    if (fa - last) / 3600 >= GAP_H:  # quiet for the whole gap: confirmed dead so far
        return None if age_f >= RECHECK_H else born + RECHECK_H * 3600
    return fa + max(3.0, 0.5 * age_f) * 3600


def read_csv(p: Path) -> list[dict]:
    if not p.exists():
        return []
    with p.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def buckets(ohlcv: list[list[float]]) -> dict[int, float]:
    return {int(c[0]): float(c[5] or 0) for c in ohlcv}


def fetch_activity(cg: CoinGecko, token: str, launch_pool: str, known_pools: list | None = None) -> dict:
    vol: dict[int, float] = {}
    pools = [launch_pool]
    if cg.plan == "pro":
        vol = buckets(cg.token_ohlcv(token, "minute", 15, 1000))
    else:
        vol = buckets(cg.pool_ohlcv(launch_pool, "minute", 15, 1000))
        migrated = known_pools[1] if known_pools and len(known_pools) > 1 else None
        # Tokens can graduate with almost no launch-pool volume (bundled or pre-bought
        # launches), so token info is checked every time until a migration is found.
        if not migrated:
            info = ((cg.token_info(token).get("data") or {}).get("attributes")) or {}
            lp = info.get("launchpad_details") or {}
            if lp.get("completed") and lp.get("migrated_destination_pool_address"):
                migrated = lp["migrated_destination_pool_address"]
        if migrated:
            pools.append(migrated)
            for t, v in buckets(cg.pool_ohlcv(migrated, "minute", 15, 1000)).items():
                vol[t] = vol.get(t, 0.0) + v
    return {"token": token, "pools": pools, "fetched_at": int(time.time()),
            "vol15": sorted(vol.items())}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max", type=int, default=0, help="limit tokens this run (0 = all)")
    ap.add_argument("--minutes", type=float, default=0, help="stop after this many minutes (0 = no limit)")
    ap.add_argument("--newest-first", action="store_true", help="work the queue from the other end")
    args = ap.parse_args()
    t0 = time.monotonic()
    ACT.mkdir(parents=True, exist_ok=True)
    reg = {r["token"]: r for r in read_csv(DATA / "registry.csv")}
    now = time.time()
    queue = []
    for b in read_csv(DATA / "baseline.csv"):
        r = reg.get(b["token"])
        if not r:
            continue
        born = datetime.fromisoformat(r["pool_created_at"].replace("Z", "+00:00")).timestamp()
        f = ACT / f"{b['token']}.json"
        cached = json.loads(f.read_text()) if f.exists() else None
        due = due_at(cached, born)
        if due is not None and due <= now:
            queue.append((cached is not None, due, b["token"], r["pool"], f, (cached or {}).get("pools")))
    queue.sort(key=lambda q: (q[0], q[1]), reverse=args.newest_first)  # first looks before re-looks, most overdue first
    print(f"due now: {len(queue)} tokens ({sum(not q[0] for q in queue)} first looks)", flush=True)
    cg = CoinGecko()
    done = 0
    for _, _, tok, pool, f, known in queue:
        if args.minutes and time.monotonic() - t0 > args.minutes * 60:
            print("time budget reached", flush=True)
            break
        try:
            data = fetch_activity(cg, tok, pool, known)
        except Exception as e:
            print(f"failed {tok}: {e}", flush=True)
            continue
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(data))
        tmp.replace(f)
        done += 1
        if done % 25 == 0:
            print(f"followed {done} tokens, calls={cg.calls}", flush=True)
        if args.max and done >= args.max:
            break
    print(f"done: refreshed {done} of {len(queue)} due tokens, calls={cg.calls}")


if __name__ == "__main__":
    main()
