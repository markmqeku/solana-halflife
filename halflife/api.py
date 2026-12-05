"""CoinGecko onchain API client.

Picks the host from the environment:
  CG_PRO_API_KEY   -> pro-api.coingecko.com (Analyst/Lite/Pro plans)
  CG_DEMO_API_KEY  -> api.coingecko.com (free Demo plan)
  neither          -> keyless public GeckoTerminal API (shared IP rate limit)
"""
from __future__ import annotations

import os
import time
from typing import Any

import requests

try:  # corporate TLS proxies: use the OS trust store, keep verification on
    import truststore

    truststore.inject_into_ssl()
except Exception:  # pragma: no cover
    pass

NETWORK = "solana"


class CoinGecko:
    def __init__(self) -> None:
        pro = os.getenv("CG_PRO_API_KEY", "").strip()
        demo = os.getenv("CG_DEMO_API_KEY", "").strip()
        self.session = requests.Session()
        self.session.headers["accept"] = "application/json"
        self.session.headers["user-agent"] = "solana-halflife/1.0"
        if pro:
            self.base = "https://pro-api.coingecko.com/api/v3/onchain"
            self.session.headers["x-cg-pro-api-key"] = pro
            self.plan, self.min_interval = "pro", 60 / 450
        elif demo:
            self.base = "https://api.coingecko.com/api/v3/onchain"
            self.session.headers["x-cg-demo-api-key"] = demo
            self.plan, self.min_interval = "demo", 60 / 25
        else:
            self.base = "https://api.geckoterminal.com/api/v2"
            self.plan, self.min_interval = "keyless", 60 / 20
        self._last = 0.0
        self.calls = 0

    # ------------------------------------------------------------------ core
    def get(self, path: str, params: dict[str, Any] | None = None, tries: int = 6) -> dict:
        url = f"{self.base}/{path.lstrip('/')}"
        delay = 5.0
        for attempt in range(tries):
            wait = self.min_interval - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            try:
                r = self.session.get(url, params=params, timeout=40)
            except requests.RequestException:
                time.sleep(delay)
                delay = min(delay * 2, 120)
                continue
            self.calls += 1
            if r.status_code == 200:
                return r.json()
            if r.status_code == 404:
                return {}
            if r.status_code in (429, 500, 502, 503, 504):
                time.sleep(delay)
                delay = min(delay * 2, 120)
                continue
            raise RuntimeError(f"{r.status_code} {url}: {r.text[:200]}")
        raise RuntimeError(f"gave up after {tries} tries: {url}")

    # ------------------------------------------------------------- endpoints
    def new_pools(self, page: int = 1) -> dict:
        return self.get(f"networks/{NETWORK}/new_pools", {"page": page, "include": "base_token,dex"})

    def megafilter(self, **params: Any) -> dict:
        params.setdefault("networks", NETWORK)
        params.setdefault("include", "base_token,dex")
        return self.get("pools/megafilter", params)

    def token_info(self, token: str) -> dict:
        return self.get(f"networks/{NETWORK}/tokens/{token}/info")

    def token_pools(self, token: str) -> dict:
        return self.get(f"networks/{NETWORK}/tokens/{token}/pools", {"include": "dex"})

    def pool_ohlcv(self, pool: str, timeframe: str = "hour", aggregate: int = 1,
                   limit: int = 1000, before: int | None = None) -> list[list[float]]:
        params: dict[str, Any] = {"aggregate": aggregate, "limit": limit}
        if before:
            params["before_timestamp"] = before
        j = self.get(f"networks/{NETWORK}/pools/{pool}/ohlcv/{timeframe}", params)
        return (j.get("data") or {}).get("attributes", {}).get("ohlcv_list", []) if j else []

    def token_ohlcv(self, token: str, timeframe: str = "hour", aggregate: int = 1,
                    limit: int = 1000, before: int | None = None) -> list[list[float]]:
        """Token-level OHLCV across all its pools (Analyst plan and above)."""
        params: dict[str, Any] = {"aggregate": aggregate, "limit": limit}
        if before:
            params["before_timestamp"] = before
        j = self.get(f"networks/{NETWORK}/tokens/{token}/ohlcv/{timeframe}", params)
        return (j.get("data") or {}).get("attributes", {}).get("ohlcv_list", []) if j else []
