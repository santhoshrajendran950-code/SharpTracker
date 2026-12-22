# Weekly sharp rescan

`production/rescan.py`, run by `run-rescan.sh` from launchd (`com.nightlyline.rescan`),
Mondays 6 AM ET with retries every 3 hours through Monday and Tuesday 6 AM. The
first good run of the week wins; later slots exit at once. Requested 2026-12-21.

## Who it looks at
Every Polymarket wallet with lifetime sports P/L >= $250K, read from the v2
sports leaderboard by cursor until P/L drops under the bar. That board is sorted
by P/L, so this is every wallet that can clear the bar, not a sample
(2026-12-21: 463 wallets).

## Who qualifies
- lifetime sports hold >= 1.5% and P/L >= $250K (`check.MIN_HOLD`, `MIN_PNL`, imported)
- 5+ sports wagers in the last 30 days: distinct markets bought, maker or taker;
  sports = gamma event tagged `sports`, not `esports`; parlays don't count
- not a data artefact: hold above 25% (P/L far beyond recorded volume) is left out

Last-30-day form (thin / cold) is reported, not used to qualify; the board still
applies it per play. 2026-12-21: 358 meet the lifetime bars, 78 also active.

## Outputs (host only, ~/.nightly-line)
`rescan/DATE.json`, `sharps-proposed.json`, `sharps.json` (live list),
`rescan-body.txt` (the weekly email), `rescan-status.json`.

`RESCAN_MODE=review` (plist default) emails the adds and drops and leaves
`sharps.json` alone until `python3 rescan.py --approve`. `auto` writes it directly.

## Failure email
Non-zero exit, a run over 60 min, or another sweep holding the lock for 30 min
emails SharpTracker5000@gmail.com with the last output. Each run also writes
`rescan-heartbeat.json` to this repo's `heartbeat` branch (status only) so a
check off the Mac can catch a run that never started.
