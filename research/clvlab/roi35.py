#!/usr/bin/env python3
"""(1) Top-CLV bettors (as of Oct 31) with 35+ graded bets and positive ROI.
(2) Point in time: does adding "35+ earlier graded bets and positive ROI so far" to the
top-tenth CLV rating pick better later bets? Own CLV, own ROI, and a follower at the next
$2,500+ fill, after the 0.75% peak fee. Note: rule chosen after the holdout had been seen."""
import sys
import numpy as np, pandas as pd
sys.argv = ["follow.py", "dev", "val", "hold", "all:q90:any"]
import follow as F
import lab

W = pd.read_pickle(f"{lab.OUT}/roi_by_wallet.pkl")
t = W[(W.tier == "top_clv") & (W.bets >= 35) & (W.roi > 0)].sort_values("z", ascending=False)
print(f"(1) top-CLV bettors with 35+ bets: {int(((W.tier=='top_clv') & (W.bets>=35)).sum())}; with positive ROI: {len(t)};"
      f" with z >= 1.645: {int((t.z >= 1.645).sum())}")
s = t[["top_league", "bets", "days", "clv", "roi", "z", "pnl", "roi_h1", "n_h1", "roi_h2", "n_h2"]].copy()
s.index = [w[:6] + "…" + w[-4:] for w in s.index]
print(s.round(3).to_string())

B, S = F.B, F.S
settled = B.won.notna().values
r = np.where(settled, B.won.values / B.price.values - 1, 0.0)
B2 = B.assign(clv=r)
sw, swx, _, _, _ = lab.pit(B2, [], settled.astype(float))
roi_prior = np.where(sw > 0, swx / np.maximum(sw, 1), 0)
clv_score, _, _, n = S["all"]
top = (n >= 10) & (clv_score >= F.TH["all"][0])
rules = {"top CLV (10+ bets)": top,
         "top CLV, 35+ graded": top & (sw >= 35),
         "top CLV, 35+ graded, ROI > 0": top & (sw >= 35) & (roi_prior > 0),
         "top CLV, 35+ graded, ROI <= 0": top & (sw >= 35) & (roi_prior <= 0)}
fee = lambda p: 0.0075 * 4 * p * (1 - p)
print("\n(2) later bets, point in time")
for name, m in rules.items():
    for per in ("dev", "val", "hold"):
        x = B[m & (B.period.values == per)]
        g = x[x.won.notna()]
        P = x.sort_values("t0").drop_duplicates("token").copy()
        P["pf"], P["lag"] = F.follower(P)
        P = P[P.pf.notna() & P.pf.between(0.03, 0.97)]
        fc = (P.close / P.pf - 1 - fee(P.pf)).values
        a = F_ci = None
        lo, hi = np.percentile([fc[np.random.default_rng(i).integers(0, len(fc), len(fc))].mean() for i in range(300)], [5, 95]) if len(fc) else (np.nan, np.nan)
        print(f"  {name:32s} {per:5s} bets {len(x):5d} bettors {x.wallet.nunique():4d}  own CLV {x.clv.mean():+.4f}"
              f"  own ROI {(g.won / g.price - 1).mean():+.4f}  | follow plays {len(P):5d} CLV after fee {fc.mean():+.4f} [{lo:+.4f},{hi:+.4f}]"
              f"  ROI after fee {(P.won / P.pf - 1 - fee(P.pf)).mean():+.4f}")
