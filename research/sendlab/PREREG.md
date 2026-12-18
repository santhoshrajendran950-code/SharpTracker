# EXP-042 pre-registration: what should populate the emails? (Santhosh, 2026-12-18)

Written before any outcome in the live holdout was cut by these rules. Already seen:
the `shadow.py --report` totals (r1, r2, r2s, r4, nba1, nba2), the `picks.py --record`
table, and every earlier experiment on the corpus (002 to 041).

## Data
| set | what | period | role |
|---|---|---|---|
| dev | T-60 research corpus | Sep 2025 to May 2026 | choose anything that needs choosing |
| val | same corpus | Jun to Oct 2026 | check; mined by earlier experiments, so weak evidence |
| live | actual emails, logged signals, and every pool position first seen by the sweep (`shadow-seen.json`) | Nov 4 to Dec 17 2026 | holdout, read once |

Play = one (game, market, side). Price = what a follower could get: corpus T-60 price, live
first 5-minute bar at or after the send. Cost 1.5 pts. Intervals 90%, resampled by game.
Follower CLV = close minus that price, before cost.

## Wallet record (point in time)
Only games that kicked off before the play's decision time. Legs in one game are averaged to
one observation. `z_roi` = sum(won - entry) / sqrt(sum p(1-p)); `t_clv` = t-stat of
(close - entry). "Credible" = 50+ games and z_roi >= 1.645. "CLV-credible" = 50+ games and t_clv >= 2.

## Rules (parameters fixed here)
CUR: v4 >= 65, gate (hold >= 1.5%, 90-day P/L >= $50K, volume >= $500K, stake >= $2.5K), uncontested.
Santhosh's ideas
- U1 ignore bet size: hold >= 5%, stake >= $500, same P/L gate, uncontested
- U2 credible ROI: 1+ credible wallet (any P/L, stake >= $500), no credible wallet opposite
- U3 CLV-credible in place of credible
- U4 both at once
- U5 U2 split by wallet inside / outside the month's top 1,100 by prior P/L (wider pool)
- U6 2+ credible wallets, none opposite
- U7 skill vote: sum of shrunk edge over all wallets on the side minus the other side, no dollars; U7$ the same weighted by dollars. Threshold = dev volume of CUR
Others
- C1 v6 bet; C2 EXP-034 gate; C3 CUR and price no worse than the sharp's entry; C4 CUR and line >= 2 pts toward
- C5 fade: side opposite a wallet with 50+ games and z_roi <= -1.645, no credible wallet with them
- C6 CUR only in leagues whose own past CUR plays are profitable (50+ plays); C7 CUR minus wallets with negative past CLV
- C8 CUR, one play per game (largest stake)
- C9 vote: 4+ of {uncontested, z_roi > 0, t_clv > 0, stake > 2x own median, line not moving away, price >= 0.50}
- C10 CUR with / against the majority of big-wallet money
Sizing on CUR: flat risk; flat to-win; v4 bands; stake vs own median; stake in dollars; quarter Kelly on shrunk edge; 1u cap per game.
Timing (live emails only): at send, +30 min, T-60, close; resting limit at the sharp's entry.

## Verdicts
- **Beats CUR**: ROI difference > 0 in val and live, and the pooled val+live difference has a
  lower bound above zero after a max-statistic (reality check) correction over all rules tested.
- **Promising**: better than CUR on ROI in dev, val and live and on follower CLV in val and live; needs a forward test.
- Otherwise **no evidence**. Rules with < 100 val plays or < 30 live plays cannot beat CUR, only be promising.

## Addendum, written before its results: price shopping (lines/ archive)
The corpus result so far says nobody on the T-60 board has a price edge, so this asks a
different question: can we send plays because of the PRICE instead of the person?
Data: hourly quotes from 11 books, MLB / NFL / NCAAF, Sep 20 to Dec 18. Fair price = median
over the other books of each book's two-way price with the margin removed (5+ books, same line,
same poll). The book being bet is left out of its own fair price.
- P1: send any side where a bettable book pays 2%+ over fair. First poll it appears, once per (game, market, side).
- P2: P1, and the quote is still there one poll later (guards against stale quotes), graded at that later quote.
- P3: the emailed plays in these sports, at the best book price at the send against the Polymarket price.
Graded on closing fair price (value vs close, last poll before kickoff) and on results where a result is known.
Split Sep 20 to Nov 3 / Nov 4 to Dec 17. Pass: value vs close above zero with a 90% interval in both halves.
