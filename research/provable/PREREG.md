# EXP-044 — Are there provably profitable Polymarket sports bettors? (pre-registration)

Written 2026-12-24, before any wallet history was pulled or any rule was scored.
Research only: nothing live (production, alerts, X, email, ledger) is touched.
Private data: `~/nl-research/provable/` (never in git). Code: `research/provable/`.

## Question

Are there Polymarket sports bettors whose flat ROI (every bet counts the same,
whatever its stake) is positive over the long run, beyond what luck among many
wallets would produce, and does it persist out of sample?

## Traps this design avoids

1. **No leaderboards.** Wallets come from a random sample of old game markets,
   not from anyone's current profit. Selection uses only bets on games before
   the cut date.
2. **Multiple testing.** Thousands of wallets produce lucky ones, so every claim
   gets (a) an out-of-sample test period never used for selection and (b) a
   luck baseline from a fair-price simulation.
3. **Survivorship in the positions API.** Losing positions are never redeemed and
   sit in the OPEN set, not CLOSED. Both are pulled (`/v2/positions` status
   CLOSED, and status OPEN with `include_archived=true`).

## Data

1. **Frame.** Every closed gamma market tagged Games (100639) whose event slug is
   one game (a gamma `/sports` league code, then teams, then the game date), with
   kickoff (`gameStartTime`, else event start, else slug date) before 2026-01-01.
2. **Market sample.** 2,000 markets drawn uniformly at random from the frame
   (seed 44). Fills from data-api `/v2/trades?condition=…&taker_only=false`
   (both legs), fills of $10+ (`filter_type=CASH&filter_amount=10`), all pages.
3. **Pool.** Wallets with at least 3 fills of $10+ in the sample. Up to 8,000
   drawn at random (seed 44). Pool size and any truncated market are reported.
4. **History.** Per sampled wallet, every position from `/v2/positions`
   (CLOSED, plus OPEN with archived) on all pages. Wallets whose pull fails or
   hits a page cap are counted and reported.
5. **Bet.** One wallet's position on one outcome of one sports game market
   (event slug classified as in 1). cost = `total_size × avg_price`;
   pnl = `total_pnl` (realized + mark at settlement); flat return r = pnl / cost;
   price p = `avg_price`; time = the game date from the event slug.
   Kept only if: resolved (CLOSED, or current price 0 or 1), cost ≥ $10,
   0.02 ≤ p ≤ 0.98. A fee-adjusted r (`total_pnl − entry_fees_usdc` over
   `total_cost_usdc`) is reported alongside in test.
6. **Market makers.** A wallet that holds both outcomes in more than 20% of its
   sports game markets (all periods) is dropped, and counted.

## Statistics (per wallet and period)

- bets, distinct games, flat ROI = mean r.
- luck z = Σ_games R_g / sqrt(Σ_games V_g), R_g = Σ r over the wallet's bets in
  game g, V_g = (Σ_bets in g sqrt((1−p)/p))² (bets in one game treated as fully
  correlated: conservative). Under a fair-price null each r has mean 0, variance (1−p)/p.
- band-adjusted r = r − mean r of all kept wallets' bets in the same 0.05-wide
  price band and the same period; band-adjusted ROI = its mean.

## Split

- Main: formation = games before 2026-01-01; test = 2026-01-01 to 2026-12-20.
- Second (if formation history allows ≥ 200 wallets with 35+ bets before
  2025-07-01): formation = before 2025-07-01; test = 2025-07-01 to 2025-12-31.
  Band means are recomputed per period of each split.

## Selection rules (formation data only, exactly these three)

- **(a)** ≥ 35 formation bets and formation z ≥ 2.
- **(b)** ≥ 100 formation bets and in the top 2% (of wallets with ≥ 100 bets) by
  shrunk band-adjusted ROI = Σ adj r / (n + 100).
- **(c)** ≥ 35 formation bets and positive band-adjusted ROI in both halves of
  the wallet's own formation bets (split by bet count, in date order).

## Test outputs per rule

- wallets selected; how many bet in test at all (the rest are quitters, counted).
- In test, pooled over the selected wallets' bets (each bet equal): flat ROI,
  band-adjusted ROI, 90% interval bootstrapped by wallet (1,000 reps), and the
  same for all other kept wallets that bet in test; the difference with its
  bootstrap interval. Primary metric: band-adjusted ROI difference.
- A rule "works" only if the 90% interval of selected-minus-others band-adjusted
  ROI is above 0. A bettor is "provably profitable" only if selected in formation
  and test z ≥ 2 on their own test bets.

## Luck baseline (formation)

- Simulate every kept formation bet as a win with probability p (pays 1/p − 1)
  else −1; bets on two outcomes of one market share one simulated result.
  200 reps. Compare the real count of wallets with ≥ 35 bets and z ≥ 2, and
  z ≥ 3, to the simulated mean and 95th percentile. Report the excess, and how
  many real z ≥ 3 wallets have test z ≥ 2 (and test ROI > 0).

## Persistence

- Spearman rank correlation of formation vs test band-adjusted ROI among wallets
  with ≥ 35 bets in both, with a bootstrap 90% interval.

## Candidates

- Top 15 formation-selected wallets (any rule) by test z, masked `0x1234…abcd`:
  bets, games, top league, formation ROI, test ROI, test z, and live vs pregame
  share where measurable (position `first_entry_at` vs gamma kickoff time).

## Not changed after seeing results

Thresholds, seeds, bands, split dates and the three rules above. Anything added
later is labelled exploratory in the report.
