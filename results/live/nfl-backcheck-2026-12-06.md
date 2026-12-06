# NFL 2026 season-to-date backcheck — 2026-12-06

Every distinct pre-game NFL position in `signals.jsonl` (last log before kickoff per wallet × market × side), weeks 1–12, graded against nflverse final scores (`research/nfl_backcheck/`). Grader agrees with the pick ledger on all 28 NFL picks it had settled. Flat 1u at the sharp's entry + 1.5% vig; follower price = entry + logged `move` (rows with a tier only). ML CLV = book no-vig close (nflverse) − entry. 90% CIs resample games. Wallet-level tables stay on the host (docs/exclusions.md).

## Overall
| cut | pos / games | W-L | ROI @ sharp entry [90% CI] | ROI @ follower price (n) | ML CLV vs book close, pts (n) |
|---|---:|---|---|---|---|
| ALL | 1001 / 160 | 513-488 | -3.1% [-9, +2] | +0.9% (528) | -0.10 (319) |
| ml | 319 / 133 | 179-140 | +3.3% [-5, +12] | +8.4% (172) | -0.10 (319) |
| spread | 496 / 135 | 245-251 | -5.8% [-13, +3] | -0.9% (264) | +nan (0) |
| total | 186 / 91 | 89-97 | -7.1% [-20, +6] | -7.8% (92) | +nan (0) |
| Wk 1-7 | 574 / 100 | 282-292 | -4.9% [-12, +3] | -0.6% (147) | +0.06 (190) |
| Wk 8-12 | 427 / 60 | 231-196 | -0.8% [-9, +7] | +1.5% (381) | -0.34 (129) |
| dog (entry<.50) | 450 / 136 | 186-264 | -5.5% [-16, +6] | +3.9% (243) | +0.38 (134) |
| fav .50-.643 | 432 / 141 | 232-200 | -3.1% [-11, +5] | -4.3% (217) | -0.12 (95) |
| fav >.643 | 119 / 68 | 95-24 | +5.5% [-5, +15] | +7.2% (68) | -0.80 (90) |
| hold<3% | 553 / 151 | 287-266 | -2.8% [-10, +5] | +0.5% (320) | -0.02 (189) |
| hold 3-5% | 187 / 86 | 104-83 | -1.6% [-16, +13] | +8.6% (102) | -0.48 (61) |
| hold 5%+ | 261 / 105 | 122-139 | -5.0% [-18, +8] | -5.1% (106) | +0.02 (69) |
| stake<10K | 320 / 132 | 159-161 | -5.0% [-15, +6] | +0.2% (180) | -0.25 (81) |
| stake 10-50K | 389 / 130 | 200-189 | -5.2% [-14, +3] | +2.3% (203) | -0.03 (124) |
| stake 50K+ | 292 / 111 | 154-138 | +1.5% [-8, +11] | -0.0% (145) | -0.08 (114) |
| contested (opposed>=1) | 460 / 84 | 229-231 | -3.3% [-11, +5] | -1.9% (329) | +0.00 (150) |
| uncontested | 264 / 109 | 142-122 | -0.8% [-16, +13] | +5.6% (199) | -0.49 (75) |
| consensus>=2, uncontested | 129 / 56 | 72-57 | +1.7% [-22, +23] | +14.7% (90) | -0.38 (44) |
| move toward | 166 / 78 | 88-78 | +8.7% [-9, +26] | +6.5% (166) | +0.29 (53) |
| move flat | 215 / 72 | 123-92 | +9.8% [-4, +24] | +9.5% (215) | +0.25 (65) |
| move away | 147 / 64 | 70-77 | -19.8% [-31, -7] | -17.8% (147) | -1.12 (54) |
| conv>=70 | 444 / 129 | 227-217 | -2.8% [-12, +6] | -2.3% (296) | -0.20 (144) |
| conv<70 | 356 / 125 | 181-175 | -3.6% [-13, +6] | +5.1% (232) | +0.01 (102) |

wallets 64

## Persistence: select on Weeks 1-7, grade Weeks 8-12
| cut | pos / games | W-L | ROI @ sharp entry [90% CI] | ROI @ follower price (n) | ML CLV vs book close, pts (n) |
|---|---:|---|---|---|---|
| top ROI (>+15%) early (6 wallets) | 95 / 32 | 49-46 | +0.3% [-24, +26] | +1.6% (91) | +0.24 (20) |
| positive early (9 wallets) | 112 / 35 | 55-57 | -6.3% [-29, +17] | -1.5% (97) | +0.17 (24) |
| negative early (11 wallets) | 131 / 46 | 81-50 | +14.8% [+0, +29] | +15.6% (115) | -0.24 (37) |
| bottom (< -15%) early (8 wallets) | 87 / 38 | 55-32 | +12.1% [-3, +27] | +12.8% (71) | -0.30 (26) |
| wallets with <5 early games / new | 184 / 49 | 95-89 | -8.6% [-20, +4] | -6.2% (169) | -0.57 (68) |
| early ML CLV > 0 (11 wallets) | 192 / 53 | 107-85 | +3.2% [-11, +16] | +5.1% (166) | -0.08 (50) |
| early ML CLV <= 0 (9 wallets) | 51 / 26 | 29-22 | +12.0% [-18, +45] | +17.5% (46) | -0.08 (11) |

Spearman early vs late wallet ROI: -0.80 over 5 wallets with >=5 games in both halves

_In-sample: every cut here was measured on the same weeks. Read as a check on EXP-030/027, not as new rules._
