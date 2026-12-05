"""Cohort definitions shared by the collector and the analysis."""
from __future__ import annotations

import hashlib

# Bonding-curve launchpads: a token's first pool here is its birth.
LAUNCHPADS = {
    "pump-fun": "Pump.fun",
    "meteora-dbc": "Meteora DBC",
    "raydium-launchlab": "Raydium LaunchLab",
}

# Sampling fraction per launchpad (pump.fun launches ~20k tokens a day).
# Every analysis weights tokens by 1 / fraction, so totals stay unbiased.
SAMPLE_FRACTION = {"pump-fun": 0.05, "meteora-dbc": 0.5, "raydium-launchlab": 0.5}


def in_sample(token: str, dex: str) -> bool:
    frac = SAMPLE_FRACTION.get(dex)
    if not frac:
        return False
    h = int(hashlib.sha256(token.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
    return h < frac


def weight(dex: str) -> float:
    return 1.0 / SAMPLE_FRACTION[dex]


def data_dir():
    """Where collected data lives (HALFLIFE_DATA overrides; CI uses a data branch)."""
    import os
    from pathlib import Path
    return Path(os.getenv("HALFLIFE_DATA", Path(__file__).resolve().parents[1] / "data"))
