#!/usr/bin/env python3
"""Send lab: max-statistic (reality check) over the PREREG rules, ROI minus CUR, game bootstrap."""
import sys
import numpy as np, pandas as pd
import lab as L
from lab import OUT


def check(T, base="CUR current rule", min_n=100, B=2000, seed=3):
    games = pd.Index(sorted(set().union(*[set(P.slug) for P in T.values()])))
    W = np.random.default_rng(seed).poisson(1, (B, len(games))).astype(np.float32)     # Poisson bootstrap by game
    est, bt = {}, {}
    for k, P in T.items():
        P = P.dropna(subset=["y"])
        if len(P) < min_n and k != base:
            continue
        ix = games.get_indexer(P.slug); s = np.bincount(ix, P.y, len(games)); n = np.bincount(ix, minlength=len(games)).astype(float)
        est[k] = s.sum() / n.sum(); bt[k] = (W @ s) / (W @ n)
    rows = []
    for k in est:
        if k == base:
            continue
        d = est[k] - est[base]; x = bt[k] - bt[base]; se = np.nanstd(x); rows.append((k, len(T[k]), est[k], d, se, (x - d) / se))
    Z = np.nanmax(np.stack([r[5] for r in rows]), axis=0); crit = np.quantile(Z, .95)
    print(f"{'rule':38}{'n':>6}{'ROI':>7}{'vs CUR':>8}{'single 90% CI':>18}{'adj. lower':>11}{'p adj':>7}   (CUR {est[base]*100:+.1f}%, {len(rows)} rules)")
    for k, n, e, d, se, _ in sorted(rows, key=lambda r: -r[3] / r[4]):
        print(f"{k:38}{n:6}{e*100:+7.1f}{d*100:+8.1f}   [{(d-1.645*se)*100:+6.1f}, {(d+1.645*se)*100:+6.1f}]{(d-crit*se)*100:+10.1f}{(Z >= d/se).mean():8.2f}")


if __name__ == "__main__":
    T = pd.read_pickle(f"{OUT}/corpus_rules.pkl")
    print("Corpus val, Jun-Oct 2026"); check({k: P[P.month >= "2026-06"] for k, P in T.items()}, min_n=50)
    print("\nWhole corpus"); check(T)
