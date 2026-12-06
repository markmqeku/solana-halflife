"""Survival check for any Solana token.

Reads the token's mint straight from the Solana chain, pulls its launch data
from the CoinGecko API, and applies the cohort's Cox model to estimate how
likely it is to still be trading 1 hour, 24 hours and 7 days after launch.

Usage:  python scripts/lookup.py <TOKEN_MINT_ADDRESS>
"""
from __future__ import annotations

import json
import os
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from halflife.api import CoinGecko  # noqa: E402
from halflife.cohort import LAUNCHPADS  # noqa: E402
from halflife.solana_rpc import largest_holders_share, mint_facts  # noqa: E402


def main(mint: str) -> None:
    data = json.loads(Path(os.getenv("HALFLIFE_OUT", ROOT / "site" / "data.json")).read_text())
    cg = CoinGecko()
    info = ((cg.token_info(mint).get("data") or {}).get("attributes")) or {}
    pools = (cg.token_pools(mint).get("data")) or []
    chain = mint_facts(mint)
    if not info and not chain.get("rpc_ok"):
        sys.exit("Token not found on CoinGecko or on Solana.")
    if chain.get("rpc_ok"):
        chain.update(largest_holders_share(mint, chain.get("supply_ui") or 0))

    first = min(pools, key=lambda p: p["attributes"]["pool_created_at"]) if pools else None
    dex = first["relationships"]["dex"]["data"]["id"] if first else None
    born = datetime.fromisoformat(first["attributes"]["pool_created_at"].replace("Z", "+00:00")) if first else None
    age_h = (datetime.now(timezone.utc) - born).total_seconds() / 3600 if born else None
    vol24 = sum(float((p["attributes"].get("volume_usd") or {}).get("h24") or 0) for p in pools)
    liq = sum(float(p["attributes"].get("reserve_in_usd") or 0) for p in pools)
    lp = info.get("launchpad_details") or {}

    print(f"\n{info.get('name') or '?'} ({info.get('symbol') or '?'})  {mint}")
    print(f"  Launched:          {born:%Y-%m-%d %H:%M UTC} on {dex} ({age_h:.1f} h ago)" if born else "  Launched: unknown")
    print(f"  Traded last 24h:   ${vol24:,.0f}    Liquidity now: ${liq:,.0f}")
    print(f"  Mint authority:    {'LIVE (supply can be inflated)' if chain.get('mint_authority_live') else 'revoked'}   [Solana chain]")
    print(f"  Freeze authority:  {'LIVE (wallets can be frozen)' if chain.get('freeze_authority_live') else 'revoked'}   [Solana chain]")
    if chain.get("rpc_top10_share") is not None:
        print(f"  Top-10 accounts:   {chain['rpc_top10_share']:.0%} of supply   [Solana chain]")
    print(f"  Developer holds:   {info.get('developer_holding_percentage') or 0}%")
    if lp:
        print(f"  Bonding curve:     {lp.get('graduation_percentage')}% filled, graduated: {bool(lp.get('completed'))}")

    model = (data.get("cox") or {}).get("model")
    if not model or dex not in LAUNCHPADS:
        print("\n  Survival model: applies to tokens launched on Pump.fun, Meteora DBC or Raydium LaunchLab.")
    else:
        x = {
            "mint_authority_live": float(bool(chain.get("mint_authority_live"))),
            "freeze_authority_live": float(bool(chain.get("freeze_authority_live"))),
            "bonding_progress": min(float(lp.get("graduation_percentage") or 100), 100) / 100,
            "dev_holds": float(float(info.get("developer_holding_percentage") or 0) > 0),
            "has_socials": float(any(info.get(k) for k in ("websites", "twitter_handle", "telegram_handle", "discord_url"))),
            "log10_entry_fdv": model["means"].get("log10_entry_fdv", 0),
        }
        for k in LAUNCHPADS:
            if k != "pump-fun":
                x[f"lp_{k}"] = float(dex == k)
        lin = sum(b * (x.get(k, model["means"][k]) - model["means"][k]) for k, b in model["beta"].items())
        s = [v ** math.exp(lin) for v in model["baseline_s"]]
        t = model["t"]
        print("\n  Chance a token like this is still trading after launch (Cox model):")
        horizon = (data.get("overall") or {}).get("horizon_h") or 0
        for hrs, label in ((1, "1 hour"), (24, "24 hours"), (168, "7 days")):
            val = f"{s[t.index(hrs)]:.0%}" if hrs <= horizon else "not yet measured (cohort too young)"
            print(f"    {label:>9}: {val}")
        print(f"  Cohort half-life: {data['headline']['median_h']} h")
        print("  Note: features are read now, so for older tokens this is a rough guide.")
    print("\n  Data by CoinGecko API · onchain checks via Solana RPC\n")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
