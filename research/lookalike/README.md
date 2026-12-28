# Look-alikes of getsonbase (2026-12-28)

Research only. Wallet-level data stays in `~/nl-research/getsonbase/` (private); the write-up
with full addresses is a private Claude Doc. Scripts, in run order:

- `cotrade.py` — every trade on the markets getsonbase traded (who bets with him, when).
- `style_pool.py` — scores the EXP-044 8,000-wallet sample (2026 bets) on his traits.
- `lineup_pool.py` — every trade on 280 random games in his leagues, Oct 1 - Dec 20 2026.
- `pull_hist.py`, `evaluate.py` — position histories and 2026 record (ROI, game-clustered z).
- `clv_pool.py`, `clv_eval.py` — quick CLV from position averages (contaminated by in-play adds; superseded).
- `fills_clv.py` — CLV and ROI from actual pregame fills vs the price at kickoff (the numbers used).
- `clvlib.py` — token price as of a time via data-api `/v2/prices-history?as_of=` (CLOB history is retired).

Findings (masked): getsonbase 68 bets, +27% flat, z 2.1, CLV +1.2% flat / +0.1% by dollars, copied by 30+ bots
within seconds. Best same-style wallet 0x95c6…1508 (CLV +2.3%, beats close 91%). Best small-stake
proof 0x5213…2a35 / 0xeaac…88d4, one operator (CLV ~+5%, z ~7 over ~12K bets, multi-sport).
Traps: avg_price of a position mixes in in-play adds, so CLV must come from fills; gamma /events
needs gzip above limit 50; v2 trades endpoint takes `condition=`, not `market=`.
