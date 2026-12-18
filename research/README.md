# nl-research — historical NFL / NCAAF backtest

Separate from ~/.nightly-line. `lib/` holds FROZEN copies of check.py (v4),
units.py (s5), settle.py and btlib.py taken 2026-09-23; production can change
without altering these results, and nothing here writes to production.

Pipeline, per window (e.g. `windows/2025-10/`):

  1. hist_slate.py     gamma: every closed NFL/CFB event in the window, main
                       markets only (ML / spread / total), tokens + settlement
  2. hist_discover.py  data-api /trades on every market, takerOnly=false,
                       fills >= $2,500 -> the wallets that bet size THEN
  3. hist_prior.py     each wallet's realised P/L and volume in the 90 days
                       BEFORE the window, from /activity -> prior hold / P/L
                       (the leaderboard cannot be read as of a past date)
  4. hist_rebuild.py   positions at T = kickoff - 60m from /activity (same
                       method as backtest/bt_rebuild.py)
  5. hist_score.py     price at T from CLOB history, settle, score with the
                       frozen v4, size with the frozen s5
  6. hist_report.py    the same tables as bt_strategies.py

Measuring against the live rule (2026-12-18). `lib/check.py` is a frozen
2026-09-23 copy and is NOT the rule that publishes: it has no thin/cold gate,
hedges per game, sides per exact market. `lib/live_rules.py` imports the live
check.py / picks.py / units.py / linemove.py (NL_LIVE, else ~/.nightly-line,
else ../production) and replays the board, the Sharp Alert email set and the
X-pick gate on these rows. `python3 live_rule.py` prints that reference line
for the whole corpus; new experiments report against it, graded at the T-60
follower price. Old scripts (xrule.py, knobs.py, rules_v5.py, cohorts.py) are
left as they were so their published numbers still reproduce. thin/cold needs
each window's 30-day prior: `hist_prior.py <window> --backfill-m30 --gate-only`.

Every stage is resumable (checkpoints in the window dir) and rate-limited to
concurrency 2 — the data-api throttles hard and a failed call is counted,
never swallowed.
