"""Direct Solana onchain checks via JSON-RPC.

Reads the token's mint account to verify mint/freeze authority and supply,
and the largest token accounts to measure holder concentration. These are
read straight from the chain, independent of any indexer.
"""
from __future__ import annotations

import os
import time

import requests

RPC_URL = os.getenv("SOLANA_RPC_URL", "https://api.mainnet-beta.solana.com")
_session = requests.Session()
_last = 0.0
MIN_INTERVAL = float(os.getenv("SOLANA_RPC_MIN_INTERVAL", "0.35"))


def _rpc(method: str, params: list, tries: int = 5):
    global _last
    delay = 2.0
    for _ in range(tries):
        wait = MIN_INTERVAL - (time.monotonic() - _last)
        if wait > 0:
            time.sleep(wait)
        _last = time.monotonic()
        try:
            r = _session.post(RPC_URL, json={"jsonrpc": "2.0", "id": 1, "method": method,
                                             "params": params}, timeout=30)
        except requests.RequestException:
            time.sleep(delay)
            delay *= 2
            continue
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(delay)
            delay *= 2
            continue
        j = r.json()
        if "error" in j:
            return None
        return j.get("result")
    return None


def mint_facts(mint: str) -> dict:
    """Mint authority, freeze authority, supply and top-10 holder share (0-1)."""
    out: dict = {"rpc_ok": False}
    acct = _rpc("getAccountInfo", [mint, {"encoding": "jsonParsed"}])
    info = (((acct or {}).get("value") or {}).get("data") or {})
    parsed = info.get("parsed", {}).get("info") if isinstance(info, dict) else None
    if not parsed:
        return out
    out.update(
        rpc_ok=True,
        mint_authority_live=parsed.get("mintAuthority") is not None,
        freeze_authority_live=parsed.get("freezeAuthority") is not None,
        decimals=parsed.get("decimals"),
        supply_ui=int(parsed.get("supply", "0")) / 10 ** int(parsed.get("decimals", 0) or 0),
        token_program=(acct["value"] or {}).get("owner"),
    )
    return out


def largest_holders_share(mint: str, supply_ui: float) -> dict:
    """Top-1 / top-10 share of supply. Heavily rate-limited on public RPC, so
    it is only used by the token lookup, not the bulk collector."""
    largest = _rpc("getTokenLargestAccounts", [mint], tries=1)
    vals = (largest or {}).get("value") or []
    if not vals or not supply_ui:
        return {}
    top = sorted((float(v.get("uiAmount") or 0) for v in vals), reverse=True)
    return {"rpc_top1_share": top[0] / supply_ui, "rpc_top10_share": sum(top[:10]) / supply_ui}
