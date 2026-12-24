#!/usr/bin/env python3
"""The carried rules on dev, val and the HOLDOUT (Jul to Oct 2026, read once), with 90% intervals.
Q1: top-decile-minus-rest CLV of later bets (resampled by wallet).
Q2: follower CLV at the next fill, before cost and after a 0.75% taker fee (Polymarket's
stated peak sports rate) and after a 1.5 pt all-in cost (resampled by game)."""
import sys
import numpy as np, pandas as pd
sys.argv = ["follow.py", "dev", "val", "hold", "all:q90:hot,league:q97:hot"]
import follow as F
import lab

B, S = F.B, F.S
print("\nQ1 persistence: CLV of later bets, top decile of all-time rating minus the rest")
for lv in ("all", "league"):
    for per in ("dev", "val", "hold"):
        m = (B.period.values == per) & (S[lv][3] >= 10)
        sc = S[lv][0][m]
        top = sc >= np.quantile(sc, 0.9)
        est, lo, hi = lab.boot_diff(B.clv.values[m], top, B.wallet.values[m])
        print(f"  {lv:7s} {per:5s} bets {m.sum():6d}  top {B.clv.values[m][top].mean():+.4f}  diff {est:+.4f} [{lo:+.4f}, {hi:+.4f}]")


def ci(x, games, reps=1000, seed=1):
    d = pd.DataFrame({"x": x, "g": games}).groupby("g").x.agg(["sum", "size"]).values
    rng = np.random.default_rng(seed)
    bs = [(lambda s: s[0] / s[1])(d[rng.integers(0, len(d), len(d))].sum(0)) for _ in range(reps)]
    return x.mean(), *np.percentile(bs, [5, 95])


print("\nQ2 follow at the next $2,500+ fill (one play per outcome)")
for r in ("all:q90:hot", "league:q97:hot"):
    P = B[F.rule_mask(r)].sort_values("t0").drop_duplicates("token").copy()
    P["pf"], P["lag"] = F.follower(P)
    for close_rule in ("any", "within2c"):
        Q = P[P.pf.notna() & P.pf.between(0.03, 0.97)]
        if close_rule == "within2c":
            Q = Q[Q.pf <= Q.p0 + 0.02]
        for per in ("dev", "val", "hold"):
            x = Q[Q.period == per]
            if not len(x):
                continue
            c0 = ci((x.close / x.pf - 1).values, x.slug.values)
            fee = 0.0075 * 4 * x.pf * (1 - x.pf)          # peak 0.75% at 50c, shrinking toward 0 and 1
            c1 = ci((x.close / x.pf - 1 - fee).values, x.slug.values)
            c2 = ci((x.close / (x.pf + 0.015) - 1).values, x.slug.values)
            g = x[x.won.notna()]
            roi = ci((g.won / g.pf - 1 - 0.0075 * 4 * g.pf * (1 - g.pf)).values, g.slug.values)
            print(f"  {r:15s} {close_rule:8s} {per:5s} plays {len(x):5d} lag {x.lag.median()/60:4.0f}m  "
                  f"pre-cost {c0[0]:+.4f} [{c0[1]:+.4f},{c0[2]:+.4f}]  after fee {c1[0]:+.4f} [{c1[1]:+.4f},{c1[2]:+.4f}]  "
                  f"after 1.5pt {c2[0]:+.4f}  ROI after fee {roi[0]:+.4f} [{roi[1]:+.4f},{roi[2]:+.4f}]")
        if close_rule == "any":
            for per in ("dev", "val", "hold"):
                x = Q[(Q.period == per) & (Q.lag <= 600)]
                c = ci((x.close / x.pf - 1 - 0.0075 * 4 * x.pf * (1 - x.pf)).values, x.slug.values)
                print(f"  {r:15s} next fill within 10 min {per:5s} plays {len(x):4d} after fee {c[0]:+.4f} [{c[1]:+.4f},{c[2]:+.4f}]")
    by = Q.assign(fc=Q.close / Q.pf - 1 - 0.0075 * 4 * Q.pf * (1 - Q.pf)).groupby(["league", "period"]).fc.agg(["size", "mean"]).unstack()
    print(f"  {r} by league, after fee (all periods)\n", by.round(4).to_string())
