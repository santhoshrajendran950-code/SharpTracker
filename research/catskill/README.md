# research/catskill — category-level wallet scoring

Reusable collector and scoring for non-sports Polymarket categories
(Economics, Politics/geopolitics, Finance, long-dated Crypto). EXP-038
(`research/exp038.py`) is the first caller: 2026 midterm politics.

Stdlib only. Data API **v2** with cursor paging. v1 URLs and Goldsky
subgraph URLs are refused.

## What is shared

| Module | Job |
|---|---|
| `http.py` | Counted GET, sweep-lock wait, test fetcher |
| `v2.py` | `/v2/trades`, `/activity`, `/positions`, `/holders`, `/user-pnl`, `/resolutions`, `/prices-history` |
| `rebuild.py` | Book from trades + splits/merges/conversions/redemptions |
| `hedges.py` | Two-sided MM removal; neg-risk hedge rule (`DOMINANT = 0.75`) |
| `freshness.py` | Dollars bought in the last 7 days before the cutoff |
| `skill.py` | Implied forecast = entry + 5 pts toward the side; log-loss advantage and Brier skill; race-clustered CI |
| `categories.py` | Same tags as `production/macro.py`; crypto dailies unsupported |
| `collect.py` | Slate → trades → activity → score |
| `store.py` | Wallet-level files under `~/nl-research/<store>/` |

Crypto **daily** BTC/ETH markets are unsupported: EXP-013 found the
population is market makers (`PORTING-TO-OTHER-MARKETS.md` §5).

## Run another category

```
python3 research/catskill_cli.py --category ECONOMICS slate
python3 research/catskill_cli.py --category ECONOMICS collect
python3 research/catskill_cli.py --category ECONOMICS score

python3 research/catskill_cli.py --category POLITICS slate
python3 research/catskill_cli.py --category FINANCE slate
python3 research/catskill_cli.py --category CRYPTO slate    # dailies skipped
python3 research/catskill_cli.py --category CRYPTO_DAILY slate   # refused
```

`--root` overrides `~/nl-research` (`$NL_RESEARCH` also works).

Wallet-level output never belongs in this repo (`docs/exclusions.md`).
