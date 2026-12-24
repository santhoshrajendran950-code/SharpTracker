# EXP-044 — Provably profitable Polymarket sports bettors? (report, 2026-12-24)

Pre-registration: [PREREG.md](PREREG.md), committed before any history was pulled.
Research only; nothing live was touched. Wallet-level data stays in `~/nl-research/provable/`.

## Headline

**Yes, they exist, and you can find them in advance with no hindsight. But most of the
edge is in live (in-play) betting, and before kickoff it is thin.**

- All three pre-registered rules picked wallets using only bets on games before 2026.
  Each group kept a positive flat ROI on its 2026 bets (every bet counts the same).
  Each beat all other wallets with a 90% interval above zero:
  rule (a) **+9.5%** flat ROI on 36.6K bets, rule (b) **+9.3%** on 28.5K,
  rule (c) **+1.7%** on 384K. All other wallets were at **−1.2% to −1.9%**.
  Results hold after a conservative fee deduction: +9.2%, +8.9% and +1.4%.
- The second split (formation before 2025-07-01, test Jul–Dec 2025) gives the same
  answer: +11.3%, +90% (only 11 wallets) and +4.1%.
- Luck accounts for most "hot" records, not all of them. Among 5,059 wallets with 35+
  pre-2026 bets, 103 had z ≥ 2. A fair-price null gives 97 (95th percentile 128), so
  there is **no excess at z ≥ 2**. At z ≥ 3 the real count is **24, against 9.4 by luck**
  (95th percentile 15). Of the 19 z ≥ 3 wallets still betting in 2026, 10 had z ≥ 2 again
  on their 2026 bets alone, with a pooled 2026 ROI of +29%.
- Ranking persists, but weakly: the rank correlation between pre-2026 and 2026
  band-adjusted ROI is **0.10** (90% interval 0.06 to 0.13; n = 2,299).
- **Live versus pregame (exploratory).** Across rules (a) and (b), the selected wallets
  made +19% and +14% on live bets but only **+1.3% and +1.2% on pregame bets**. With the
  same rules re-run on pregame bets only, (a) and (b) no longer clear the bar, because
  their intervals touch zero. Only (c) still does: +1.2% flat ROI, against −1.4% for
  everyone else. The pregame luck baseline shows **no excess at all**: 68 wallets with
  z ≥ 2 against 74 by luck, and none of the 8 pregame z ≥ 3 wallets repeated.
- **Individuals.** 27 of the 762 selected wallets still active in 2026 had a 2026 z ≥ 2,
  against about 17 by luck. So roughly 10 can be called provably profitable, and only
  about 8 of the 27 bet mostly pregame. The clearest pregame case is
  0x682f…3265: 4,558 2026 bets, mostly NBA and soccer, median stake $30, flat ROI +14%,
  z 7.9, first entry before kickoff on 97% of bets.

So your hunch holds: some people beat this market for a long time, whatever their unit
size. But they are few. A large share of them earn it by trading in play, where speed
matters, and the pregame edge that can be separated from luck is about +1 to +2% flat.
EXP-043 found that following loses that much to the follower's delay and the fee.

## Data

| step | result |
|---|---|
| Frame: closed gamma Games markets, one-game event slug, kickoff before 2026 | 81,735 markets (1,432 in 2024, the rest 2025; none earlier carry a game slug) |
| Random sample (seed 44) | 2,000 markets; 388,189 fills of $10+ (both legs), 0 failed |
| Wallets with any $10+ fill / pool (3+ fills) | 44,972 / **13,995** |
| Sampled wallets (seed 44) | 8,000; position history pulled for all 8,000 |
| History truncated at the page cap | **0** (largest wallet 291K positions); 1 transient failure, retried |
| Market makers dropped (both outcomes in > 20% of markets) | **1,004** of 8,000 |
| Kept bets (resolved, cost ≥ $10, 0.02 ≤ p ≤ 0.98) | 2.67M bets, 6,958 wallets; 2023: 226, 2024: 58K, 2025: 1.03M, 2026: 1.58M |
| Live share of all kept bets (first entry at or after kickoff) | 43% (kickoff found for 99.9%) |

## Main split (formation before 2026-01-01, test 2026-01-01 to 2026-12-20)

Formation: 1.09M bets; 5,059 wallets with 35+ bets; mean r −0.0%. Test: 1.58M bets, 4,429 wallets, mean r −1.0%.

| rule | picked | bet in test | quit | test bets | test flat ROI [90%] | fee-adj | test band-adj ROI [90%] | others flat / adj | band-adj diff [90%] | test z ≥ 2 | wallets adj > 0 | median wallet adj | without heaviest |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| (a) 35+ bets, z ≥ 2 | 103 | 76 | 27 | 36,598 | +9.5% [+3.7, +18.4] | +9.2% | +10.6% [+5.0, +19.2] | −1.2% / −0.3% | **+10.9% [+5.2, +19.6]** | 13 | 43/76 | +2.7% | +11.6% |
| (b) 100+ bets, top 2% shrunk adj | 56 | 44 | 12 | 28,468 | +9.3% [+5.1, +14.9] | +8.9% | +9.7% [+6.3, +14.7] | −1.2% / −0.2% | **+9.9% [+6.3, +15.0]** | 11 | 29/44 | +6.3% | +10.9% |
| (c) 35+ bets, adj > 0 both halves | 1,032 | 752 | 280 | 384,059 | +1.7% [+0.8, +2.6] | +1.4% | +2.8% [+1.9, +3.7] | −1.9% / −0.9% | **+3.7% [+2.7, +4.8]** | 26 | 327/752 | −1.7% | +2.6% |

Intervals are bootstrapped by wallet (1,000 reps). The last three columns are exploratory
concentration checks. Under rule (c), the typical selected wallet is not profitable: its
median is −1.7%. The gain is pooled and comes from high-volume wallets, but no single
wallet drives it.

**Luck baseline (formation, 5,059 wallets, 200 fair-price reps)**

| | real | null mean | null 95th pct | null max |
|---|---|---|---|---|
| z ≥ 2 | 103 | 96.8 | 128 | 152 |
| z ≥ 3 | **24** | 9.4 | 15 | 25 |

The 24 wallets with z ≥ 3: 19 bet in test, 10 had test z ≥ 2, and 14 had a positive test ROI.
Their pooled test ROI was +28.8% (band-adjusted +29.0%).

**Persistence:** Spearman 0.097 [0.063, 0.135] on band-adjusted ROI (raw ROI 0.091), n = 2,299 wallets with 35+ bets in both periods.

## Second split (formation before 2025-07-01, test 2025-07-01 to 2025-12-31)

Formation: 280K bets; 1,838 wallets with 35+ bets. Test: 805K bets. There were no
sports fees before 2026, so the fee-adjusted ROI equals the flat ROI.

| rule | picked | bet in test | quit | test bets | test flat ROI [90%] | band-adj diff [90%] | test z ≥ 2 |
|---|---|---|---|---|---|---|---|
| (a) | 50 | 41 | 9 | 13,847 | +11.3% [+2.8, +33.4] | +10.8% [+2.7, +31.4] | 3 |
| (b) | 14 | 11 | 3 | 1,593 | +90.5% [+26.0, +154.3] | +84.7% [+21.7, +148.1] | 4 |
| (c) | 406 | 327 | 79 | 51,342 | +4.1% [+1.6, +7.7] | +4.2% [+1.8, +7.7] | 12 |

Luck: z ≥ 2 was 50 against 40.6 by luck (95th percentile 63); z ≥ 3 was 7 against 4.1
(95th percentile 9), so there is no clear excess. Persistence was 0.083 [0.005, 0.158], n = 572.

## Exploratory: live versus pregame (not pre-registered)

A bet is pregame if the position's first entry (`first_entry_at`) came before the gamma
kickoff. Positions that were opened pregame and added to in play still count as pregame,
so the live share is a lower bound.

Main-split rules, test bets split by kind (band-adjusted ROI):

| rule | live share | pregame flat / adj [90%] | others pregame adj | live flat / adj [90%] | others live adj |
|---|---|---|---|---|---|
| (a) | 46% | +1.3% / +2.4% [+0.9, +4.1] | +0.4% | +19.1% / +20.3% [+8.8, +38.5] | −0.9% |
| (b) | 64% | +1.2% / +2.9% [+0.7, +6.2] | +0.4% | +13.7% / +13.6% [+8.9, +19.9] | −0.8% |
| (c) | 38% | +1.1% / +2.2% [+1.3, +2.9] | −0.3% | +2.6% / +3.8% [+1.8, +6.0] | −1.5% |

Rules re-run on pregame bets only, for both selection and test:

| rule | picked | bet in test | test flat ROI [90%] | fee-adj | band-adj diff [90%] | test z ≥ 2 |
|---|---|---|---|---|---|---|
| (a) | 68 | 52 | +0.8% [−0.9, +2.2] | +0.6% | +1.6% [−0.0, +2.9] | 0 |
| (b) | 36 | 31 | +2.8% [−1.3, +7.6] | +2.6% | +4.3% [−0.1, +9.5] | 1 |
| (c) | 840 | 610 | +1.2% [+0.3, +2.0] | +0.9% | **+2.5% [+1.7, +3.4]** | 15 |

Pregame luck: z ≥ 2 was 68 against 74.2 by luck (95th percentile 99); z ≥ 3 was 8 against
5.9 (95th percentile 11). None of the 8 had test z ≥ 2. Persistence was 0.059 [0.016, 0.103].

## Strongest 15 candidates (formation-selected, ranked by 2026 z)

| wallet | rules | 2026 bets | games | top league | pre-2026 bets | pre-2026 ROI | 2026 ROI | 2026 z | live share 2026 | median stake |
|---|---|---|---|---|---|---|---|---|---|---|
| 0xbb0b…3790 | a,c | 1,176 | 833 | nba | 36 | +360% | +130% | 9.5 | 99% live | $63 |
| 0x682f…3265 | c | 4,558 | 4,001 | nba | 765 | +3.9% | +14.4% | 7.9 | 3% live | $30 |
| 0x71cd…912d | a,b,c | 78 | 67 | nhl | 650 | +172% | +319% | 5.8 | 87% live | $70 |
| 0x205b…d66a | c | 3,444 | 2,470 | atp | 342 | +3.6% | +3.9% | 4.4 | 97% live | $58 |
| 0x86c8…c867 | c | 2,741 | 2,338 | atp | 80 | +31.7% | +12.4% | 4.2 | 86% live | $283 |
| 0x85c2…00f8 | a,c | 10 | 9 | wta | 60 | +59.2% | +208% | 4.1 | 100% live | $856 |
| 0x1bcb…b05a | b | 783 | 515 | dota2 | 263 | +20.8% | +20.6% | 3.5 | 89% live | $438 |
| 0x9fad…5a9f | c | 5,864 | 3,022 | nba | 2,954 | +6.0% | +9.7% | 3.4 | 20% live | $2,032 |
| 0xe542…0a37 | a,b,c | 965 | 656 | atp | 503 | +31.1% | +31.0% | 3.3 | 69% live | $99 |
| 0x9c76…c926 | c | 16,745 | 9,797 | atp | 391 | +12.2% | +4.8% | 3.3 | 7% live | $130 |
| 0xf0f6…f699 | a,b,c | 272 | 189 | epl | 213 | +39.2% | +32.0% | 3.2 | 88% live | $452 |
| 0x1e9b…829e | c | 1,353 | 963 | lal | 563 | +7.3% | +13.5% | 3.0 | 81% live | $20 |
| 0x1b61…78e8 | a,c | 33 | 26 | nba | 37 | +154% | +57.2% | 2.9 | 100% live | $30 |
| 0xd1ad…fabc | c | 421 | 201 | bun | 202 | +2.2% | +19.4% | 2.8 | 100% live | $150 |
| 0xb589…33d4 | a,b,c | 481 | 321 | nba | 418 | +19.7% | +54.4% | 2.8 | 99% live | $125 |

The live winners with huge ROI, such as 0xbb0b…3790 and 0x71cd…912d, buy 2–3¢ tokens in
play and win far more often than the price says: 42% of 0xbb0b's bets won, at an average
price of 0.17. That points to trading against stale in-play quotes, which is a speed edge,
not handicapping. Mostly-pregame wallets with 2026 z ≥ 2: 0x682f…3265, 0x9fad…5a9f,
0x9c76…c926, 0x339a…1eae, 0xf9f1…23ee, 0x6ffb…a834, 0x383b…c4fe and 0xc96a…396a.

## Definitions and deviations

- Bet = one wallet's position on one outcome token. cost = `total_size × avg_price`,
  r = `total_pnl` / cost, p = `avg_price`, time = the game date in the event slug.
- **Deviation:** `total_cost_usdc` turned out to be the basis of the *current* holding,
  close to 0 on exited positions. The fee-adjusted r therefore uses
  (pnl − `entry_fees_usdc`) / (cost + `entry_fees_usdc`). This is conservative, because
  it assumes pnl does not already deduct fees.
- Losing positions are never redeemed. They sit in the OPEN set (status REDEEMABLE,
  price 0), so OPEN with `include_archived=true` was pulled next to CLOSED.
  They hold 31% of all losing bets. Without them the average bet looks like +15.7%
  instead of −0.6%.

## What broke, and the traps for next time

- **The data-api v2 cursor silently ends a walk if the cursor is sent without the
  original query parameters.** It returns an empty page with `has_more:false` on
  `/v2/trades`, and a 400 on `/v2/positions` without `user`. The first pool pass cut 94
  big markets at 1,000 fills. I fixed it and re-pulled them, which took the pool from
  9,567 to 13,995 wallets. Always resend every parameter with `cursor`.
- The history pull took about 2h40m, using two polite workers (6 and 3 concurrent
  requests) and 0 rate-limit (429) replies. That is over the ~2h guide, but I did not
  shrink the sample.
- Kickoffs: gamma `startTime` is in microseconds once parsed by pandas; converting it as
  nanoseconds broke the first live-share pass. This is fixed in `liveshare.py`.
- Polymarket game slugs begin in mid-2024. Earlier sports markets use free-form slugs
  and are outside the frame.

## Reproduce

`pv.py` holds the shared fetch code (it waits on the live-sweep lock and backs off on
429). It needs `~/nl-research/provable/raw/sports.json` (gamma `/sports`). Run, in order:
`frame.py` → `pool.py` → `history.py` (`PV_CONC`, `PV_REVERSE` for a second worker) →
`build.py` → `analyze.py` → `liveshare.py` → `kickoffs.py` → `explore.py`.
