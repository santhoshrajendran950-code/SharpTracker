# What should populate the alert emails? (EXP-042)

December 18, 2026

## Answer

- **No tested way of choosing or sizing plays by trader reliably beats the current rule.** Of the 15 alternatives that could be tested on both the history and the real emails, none passed either test written down in advance (a clear win, or a consistent lead on both return and closing price).
- **The emails have roughly broken even to lost slightly.** At the Polymarket price right after each email, plus a 1.5 point cost, 1,080 graded plays went 551-529, a return of -3.8% (90% range -9.3% to +1.7%). From November 4 on it was -0.1% on 470 plays (-8.8% to +9.1%).
- **The one lead is price, not people.** Where a regular sportsbook paid at least 2% over the consensus fair price, the bet beat the closing price by 0.87% before November 4 and 0.73% after. Both ranges are above zero. It is small, rests on 243 plays, and two choices in that test were made after the first look, so it needs a forward log before any use.

## The specific ideas

| Idea | Sep 2025 to May 2026 | Jun to Oct 2026 | Real emails period, Nov 4 on | Finding |
|---|---|---|---|---|
| Current rule | +1.2% | -6.0% | -0.1% | Baseline |
| Ignore bet size, require a 5% hold | +0.4% | -7.0% | +5.1% | Not consistent |
| Credible long-term ROI | -1.4% | -3.6% | -8.9% | No evidence it helps |
| Credible record of beating the close | -0.7% | +0.5% | -5.9% | No evidence it helps |
| Both at once | +1.4% | 0.0% | -16.2% (89 plays) | Not consistent |
| Skill vote across traders, no dollars | -3.6% | -1.3% | -6.2% | No evidence it helps |
| Credible traders outside the top 1,100 | -1.1% | +9.6% (273 plays) | Cannot be tested | Open |

"Credible" means 50 or more past games and a record that luck alone would produce about 5% of the time, using only games that started before the play.

**Long-term ROI.** For 139 traders with 50 or more games both before and after March 1, 2026, ROI in the first half said almost nothing about ROI in the second (rank correlation 0.04). The best quarter in the first half was slightly negative in the second. Beating the closing price does persist (0.65), but a follower betting later at the market price does not capture it.

**A wider scan.** The only positive sign was June to October, and its range still included zero (-0.7% to +20.4%). The live sweep stores only the top 1,100, so settling this means logging more traders first.

**Dollars.** Bigger bets were not better: from November 4 the plays returned +4.8% under $10K, -2.4% from $10K to $50K and -13.5% above $50K. The ranges overlap heavily and June to October ran the other way, so this supports not rewarding size. It does not support penalising it.

**Unit sizing.** No scheme reliably beat flat betting.

| Scheme, emails from Nov 4 (470 plays) | Return | Difference from flat, 90% range |
|---|---|---|
| Flat, risk 1 unit | -0.1% | |
| Flat, to win 1 unit | +1.1% | -2.7 to +4.8 |
| Score bands (half, 1, 2 units) | -1.2% | -4.5 to +2.0 |
| More when the trader bets above their own median | -6.1% | -11.4 to -0.7 |
| More when the dollars are bigger | -1.9% | -3.9 to +0.2 |
| Quarter Kelly on credible edge | +3.4% | -4.7 to +11.7 |

Quarter Kelly was mixed on the long history (-1.7% against +1.2% for flat, then -2.9% against -6.0%), and no gain was distinguishable from luck. Sizing up on unusually large bets did worse than flat on the emails, with no difference on the long history.

## Other tests

- **Timing.** Betting right after the email, 30 minutes later, an hour before the game or at the close gave the same result within 0.5 points. Speed is not the problem.
- **Waiting for the trader's own price.** The order filled on 55% of plays and returned +1.2% (-7.0% to +9.0%). Not distinguishable from zero.
- **Best sportsbook price for emailed plays.** On 255 football and baseball plays, the best of eight books returned -0.2% against -3.1% at Polymarket plus cost. Most of that gap is the assumed cost. The raw prices were nearly equal.
- **Other selection rules.** Fading proven losers, following line moves, one play per game, profitable leagues only, and dropping traders with a poor closing record all failed to hold up. Keeping only plays the rest of the pool agrees with returned more in each period (+2.5%, -5.8%, +5.6%), but by just 0.2 points in the middle one. It did worse against the closing price, and the history measured agreement in dollars while the live test counted heads.

## How far to trust this

- The rules and the pass test were committed before the results. History covers 28,469 games. November 4 to December 17 had not been used to choose a rule, though running totals for six silent test rules had been seen.
- A rule passed only if it beat the current one in both June to October and November 4 on, with a pooled range above zero after allowing for the number of rules tried. The closest was the closing-record rule, at +3.4 points with an adjusted p-value of 0.70.
- This cannot rule out a small edge. With 470 plays, the range on return is about 9 points either way. A true 2 to 3 point improvement would not show.
- Of 1,442 emailed plays, 19 could not be matched to a market and 180 have no usable price or result. Removing repeats of the same play leaves 1,080.
- September and October have only 30 to 60 minute prices. An early run wrongly used in-play prices for about 40 of those plays. That is fixed, and all figures here come from the corrected run.
- For the sportsbook test, the method for removing the book's margin and the decision to leave out one thin exchange came after the first look. Available bet size was not checked, and it covers only NFL, NCAAF and MLB.
- The test that compares plays with the wider pool uses the pool an hour before the game, so it may know slightly more than the email did.

## Problems found in the live system (nothing was changed)

1. **Closing prices stopped recording around December 10.** Polymarket retired the price service the job uses. The closing-price measure and the NBA forward test are blind until it moves to the new service.
2. **No graded recommended pick has been published since October 20.** The two-sharp gate almost never fires.
3. **The profit gate looks at the last 30 days.** That was a deliberate November 5 change, but it works against a long-term ROI approach, and the rules document still describes the older version.

## Recommended next step

Fix the closing prices, then log sportsbook price plays silently beside the current emails. Judge them at 300 plays: value against the close must be above zero with a 90% range, at prices that were really available. Keep bets flat and leave the selection rule alone until then.

Code: `research/sendlab/`. Rules fixed in advance: `research/sendlab/PREREG.md`.
