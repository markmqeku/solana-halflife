# Solana Half-Life

**How long do new Solana tokens actually survive?** A live survival study of every new launchpad token on Solana (Pump.fun, Meteora DBC, Raydium LaunchLab), built on CoinGecko API data and analysed the way medical researchers study patient survival.

**Live dashboard:** https://markmqeku.github.io/solana-halflife/

![Dashboard](docs/screenshot-hero.png)

## What it answers
- **The half-life:** how many hours until half of all new tokens stop trading.
- **Who lasts:** survival by launchpad, and by what is visible within minutes of launch (live mint authority, developer holdings, socials, bonding-curve progress).
- **Each factor's own effect:** a Cox model separates the effect of each launch feature from the others, with hazard ratios and 95% confidence intervals.
- **Any token, on demand:** `python scripts/lookup.py <mint>` reads the token from the Solana chain and CoinGecko, then gives its chance of still trading at 1 hour, 24 hours and 7 days.

Most launch dashboards count dead tokens. This one handles what counts miss:
- **Censoring.** Tokens that are still alive aren't counted as dead or dropped.
- **Sampling weights.** A fixed random sample is weighted back to all launches.
- **Baseline-only predictors.** Features are measured before the outcome is known, so there's no look-ahead bias.
- **A published false-death check.** The share of "dead" tokens that later traded again.
- **Sensitivity analysis.** The headline is repeated at $100, $500 and $1,000 activity bars.

## How it works

```
CoinGecko new_pools ──► registry (every launch, within minutes)
        │  random sample (5% Pump.fun, 50% others, weighted back)
        ▼
baseline at entry: CoinGecko token info + Solana RPC mint account
        ▼
follow-up: 15-minute volume per pool (+ migrated pool after graduation)
        ▼
analysis: weighted Kaplan–Meier, median survival, Cox PH ──► site/data.json ──► dashboard
```

**Definition of death:** a token dies at the end of its last hour with at least $500 traded, as long as no later hour reaches $500 for 24 hours. Tokens that are still active are right-censored at their last active hour.

## How CoinGecko API is used
CoinGecko data drives every number on the page.

| Endpoint | Used for |
|---|---|
| `/onchain/networks/solana/new_pools` | Detecting every new launchpad pool within minutes; launch time, entry FDV, entry liquidity, first-hour buys/sells |
| `/onchain/networks/solana/tokens/{address}/info` | Baseline features: developer holding %, socials, bonding-curve progress (`launchpad_details`), graduation and the migrated pool |
| `/onchain/networks/solana/pools/{pool}/ohlcv/minute?aggregate=15` | The 15-minute trading-volume history that defines when a token stops trading |
| `/onchain/networks/solana/tokens/{address}/ohlcv/minute` (Analyst plan) | Token-level volume across all pools when an Analyst key is set |
| `/onchain/networks/solana/tokens/{address}/pools` | Finding a token's launch pool in the lookup tool |

The client (`halflife/api.py`) uses a Pro/Analyst key, a Demo key or the keyless GeckoTerminal API, whichever is available. Data is attributed as "Data by CoinGecko API" on the dashboard and in the CLI.

## How Solana is used
- **Onchain verification at launch.** For every sampled token, `halflife/solana_rpc.py` reads the SPL/Token-2022 mint account directly from Solana (`getAccountInfo`, jsonParsed). It records whether **mint authority** and **freeze authority** are still live, plus supply and token program. These chain-verified flags are predictors in the survival model.
- **Holder concentration** (`getTokenLargestAccounts`) in the lookup tool.
- Every token studied is a Solana launchpad token, and survival is measured from its onchain trading.

## Run it yourself

```bash
git clone https://github.com/markmqeku/solana-halflife && cd solana-halflife
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env          # optional: add a CoinGecko key (works keyless too)

python scripts/collect_loop.py --once     # record new launches + baseline
python scripts/follow_up.py               # follow every sampled token
python scripts/analyze.py                 # survival analysis -> site/data.json
python -m http.server -d site 8000        # open http://localhost:8000

python scripts/lookup.py <TOKEN_MINT>     # survival check for one token
python -m pytest tests                    # tests for the death rule
```

Load the key into your shell first, e.g. `export $(cat .env | xargs)`; on Windows, set it in the environment. Without a key the keyless API is used, which is slower.

**Automation:** `.github/workflows/collect.yml` records launches every 10 minutes into a `data` branch. `refresh.yml` reruns follow-up and analysis every 2 hours and deploys the site to GitHub Pages. API keys live only in GitHub Secrets.

## Screenshots
| | |
|---|---|
| ![Survival curves](docs/screenshot-km.png) | ![Risk factors](docs/screenshot-cox.png) |

## Built during the hackathon
Everything in this repository was built from 5 December 2026 for the Superteam × CoinGecko **Long Tail** hackathon (Analytics, Data & Media track). No earlier code is reused.

## Limits
- Volume can include wash trading; the $500/hour bar and the sensitivity table reduce its effect.
- Survival is measured over the follow-up window so far, and long-horizon estimates tighten as the cohort ages.
- A research tool, not a recommendation.

*Data by [CoinGecko API](https://www.coingecko.com/en/api).*
