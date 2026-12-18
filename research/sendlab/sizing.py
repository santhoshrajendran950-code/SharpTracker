#!/usr/bin/env python3
"""Send lab: unit sizing on one fixed set of plays (PREREG). Every scheme is rescaled to
the same average stake (1u), so only WHERE the money goes differs. p = share of 2,000
random re-deals of the same sizes (within month) that did at least as well on ROI."""
import sys
import numpy as np, pandas as pd
import lab as L
from lab import OUT


def schemes(P):
    q = np.minimum(.99, P.now.to_numpy() + L.VIG); dec = 1 / q
    rel = (P.stake / P.med).to_numpy(float)
    ed = P.edge.fillna(0).to_numpy()
    S = {"flat, risk 1u": np.ones(len(P)),
         "flat, to win 1u": 1 / (dec - 1),
         "v4 bands (65-69 half, 70-79 1u, 80+ 2u)": np.select([P.conv < 70, P.conv < 80], [.5, 1], 2.),
         "by trader's bet vs own median (0.5-3u)": np.where(np.isfinite(rel), np.clip(rel / 2, .5, 3), 1.),
         "by dollars bet (log scale, 1-3u)": np.clip(np.log10(P.stake.to_numpy() / 1000), 1, 3),
         "quarter Kelly on the trader's credible edge": np.clip(ed, 0, None) / (1 - q) * .25 + 1e-4}
    n = P.groupby("slug").slug.transform("size").to_numpy()
    S["1u per game, split across its plays"] = 1 / n
    return S


def table(P, title, B=2000):
    P = P.sort_values("kickoff_ts").reset_index(drop=True)
    y = P.y.to_numpy(); rng = np.random.default_rng(1)
    gi = P.groupby("slug").ngroup().to_numpy(); G = gi.max() + 1
    W = rng.multinomial(G, np.ones(G) / G, B)                        # game bootstrap weights
    months = [np.flatnonzero(P.month == m) for m in P.month.unique()]
    print(f"\n{title}: {len(P)} plays, {G} games\n{'scheme':46}{'ROI':>7}  90% CI          vs flat 90% CI      p(random)  maxDD(u)  ROI/vol")
    base = None
    for k, s in schemes(P).items():
        s = s / s.mean(); pn = s * y
        a, b = np.bincount(gi, pn, G), np.bincount(gi, s, G)
        bt = (W @ a) / (W @ b)
        if base is None:
            base = bt
        sh = np.zeros(B)
        for ix in months:
            r = rng.random((B, len(ix))).argsort(1)
            sh += (s[ix][r] * y[ix]).sum(1)
        roi = pn.sum() / s.sum(); cum = np.cumsum(pn); dd = (np.maximum.accumulate(np.r_[0, cum])[1:] - cum).max()
        d = np.percentile((bt - base) * 100, [5, 95]); c = np.percentile(bt * 100, [5, 95])
        pv = (sh / s.sum() >= roi - 1e-12).mean()
        print(f"{k:46}{roi*100:+7.1f}  [{c[0]:+.1f}, {c[1]:+.1f}]".ljust(72) + f"[{d[0]:+.1f}, {d[1]:+.1f}]".ljust(20)
              + f"{'' if k.startswith('flat, risk') else f'{pv:.2f}':>8}{dd:10.1f}{pn.mean()/pn.std():+9.3f}")


if __name__ == "__main__":
    T = pd.read_pickle(f"{OUT}/corpus_rules.pkl")
    P = T["CUR current rule"]
    table(P[P.month < "2026-06"], "Corpus dev"); table(P[P.month >= "2026-06"], "Corpus val")
