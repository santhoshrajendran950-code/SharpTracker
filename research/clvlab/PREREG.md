# EXP-043 pre-registration: rate bettors by closing line value (Santhosh, 2026-12-23)

Written before any bet was cut by a rating. Already seen: the overall and per-league mean
CLV of all pregame bets (+0.16% overall), and every earlier experiment (EXP-002 to 042,
incl. EXP-042's finding that trader-level CLV persists, rank corr 0.65, but a "CLV-credible"
send rule did not beat the current one).

## Data
Every $2,500+ fill (maker and taker legs) on 56,603 game markets, Sep 2025 to Oct 2026, from
the research windows. 285k pregame bets by 19.3k wallets. A bet = one wallet's pregame fills on
one outcome token, summed (VWAP). Close = last Polymarket price at or before kickoff.
CLV = close / price - 1. Usable: price 0.05-0.95, close 0.02-0.98, wallet not two-sided in that
market (both outcomes, smaller side >= 25% of larger). In-play fills are kept apart.

| set | bets kicking off | role |
|---|---|---|
| dev | before 2026-03-01 | choose weighting, granularity, shrinkage, thresholds |
| val | 2026-03-01 to 2026-06-30 | check the dev choices; pick at most 3 rules to carry |
| holdout | 2026-07-01 to 2026-10-31 | read once, for the carried rules only |

## Rating (point in time)
At a bet's first fill t0, a wallet's rating in a segment uses only its earlier bets in that
segment whose game kicked off before t0. All time = every such bet; last month = those that
kicked off in the 30 days before t0. Score = weighted mean CLV shrunk toward 0:
mean * n_eff / (n_eff + k), n_eff = (sum w)^2 / sum w^2.

Bet weights, relative to the wallet's own average stake before the bet (r = stake / avg):
equal (w = 1), linear (w = r, capped at 10), sqrt (w = sqrt r), log (w = log2(1 + r)),
capped (w = clip(r, 0.25, 4)), dollars (w = stake, for reference only).

Granularities: all bets; league; league x market type; league x market type x favourite/dog;
league x market type x hours before kickoff (<1, 1-6, 6-24, 24+); the last two combined;
and a hierarchy that shrinks each fine segment toward its parent.

## Questions and tests
1. Does past CLV predict later CLV? Bet-level: later bet's CLV against the bettor's rating at
   that moment. Report top-decile minus rest and rank correlation, 90% intervals resampled by wallet.
2. Can a follower profit? Play = first fill of a bet by a wallet rated above threshold in that
   segment (and optionally last month not cold). Follower price = the next $2,500+ fill on that
   outcome by another wallet at least 60 s later and before kickoff. Grade CLV at the follower
   price and result ROI, with and without "price still close" (follower price <= trader price + 2c).
   Cost assumption 1.5 pts, reported before and after.
3. How often do well-rated bettors bet in play? Share of their fills and dollars after kickoff.

## Verdicts
- **Predicts**: top-decile minus rest > 0 with 90% interval above zero in dev, val and holdout.
- **Followable**: follower CLV after 1.5 pt cost > 0 in val and holdout with 90% interval above zero,
  and result ROI not below zero beyond its interval. Below 200 val or 100 holdout plays: promising at most.
- Number of configurations tried is reported next to every result.

## Addendum, 2026-12-23, after the holdout
A command-line parsing bug in follow.py (a single rule name was read as a period) printed all
24 follow rules on the holdout, not only the two carried. Fixed. No rule beat the fee there.
