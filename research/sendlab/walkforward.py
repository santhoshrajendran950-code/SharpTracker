#!/usr/bin/env python3
"""Send lab, added AFTER the pre-registration (exploratory): two adaptive selectors.
A. each month, send whichever PREREG rule did best on all earlier months.
B. ridge on FOLLOWER CLV (close minus T-60 price), refit monthly on earlier months only;
   send the top tenth. CLV is ~20x less noisy than win/loss, so it can learn from less."""
import numpy as np, pandas as pd
import lab as L
from lab import OUT

T = pd.read_pickle(f"{OUT}/corpus_rules.pkl")
D = pd.read_pickle(f"{OUT}/corpus_feat.pkl")


def show(nm, P):
    s = L.summary(P)
    print(f"{nm:48}{s['n']:6}{s['games']:6}{s['roi']:+7.1f} [{s['lo']:+.1f}, {s['hi']:+.1f}]  CLV {s['clv']:+.2f} se {s['clv_se']:.2f}")


months = sorted(D.month.unique()); start = "2026-01"
CUR = T["CUR current rule"]
for crit in ("y", "fclv"):
    out, picks = [], []
    for m in months:
        if m < start:
            continue
        best = max((k for k in T if (T[k].month < m).sum() >= 100), key=lambda k: T[k][T[k].month < m][crit].mean())
        out.append(T[best][T[best].month == m]); picks.append(best.split()[0])
    show(f"A. last best rule by {'ROI' if crit == 'y' else 'CLV'}", pd.concat(out)); print("    ", picks)
show("   CUR, same months", CUR[CUR.month >= start])

P = L.plays(D, D.ok & (D.stake >= 2500) & D.grp.isin(["side", "total"])).dropna(subset=["fclv"]).copy()
X = pd.DataFrame({
    "move": P.move.clip(-15, 15), "absmove": P.move.abs().clip(0, 15), "px": P.now - .5, "px2": (P.now - .5) ** 2,
    "hold": P.prior_hold.clip(-20, 30), "pnl": np.sign(P.prior_pnl) * np.log10(1 + P.prior_pnl.abs()), "stake": np.log10(P.stake),
    "rel": np.log(P.stake / P.med).clip(-4, 4).fillna(0), "z": P.z_roi.clip(-4, 4).fillna(0), "tclv": P.t_clv.clip(-6, 6).fillna(0),
    "n": np.log10(1 + P.n), "sh_on": P.sharp_on.clip(0, 5), "sh_opp": P.sharp_opp.clip(0, 5), "cc_on": P.ccred_on.clip(0, 5),
    "cc_opp": P.ccred_opp.clip(0, 5), "big_on": P.big_on.clip(0, 15), "big_opp": P.big_opp.clip(0, 15),
    "share": (P.usd_on / P.usd_tot.replace(0, np.nan)).fillna(.5), "total": (P.grp == "total") * 1.})
for lg in P.league.value_counts().index[:8]:
    X["lg_" + lg] = (P.league == lg) * 1.
X = X.to_numpy(float); y = P.fclv.clip(-8, 8).to_numpy(); P["pred"] = np.nan; mo = P.month.to_numpy(); pred = np.full(len(P), np.nan)
for m in months:
    if m < start:
        continue
    tr = mo < m; te = mo == m
    if not te.any():
        continue
    mu, sd = X[tr].mean(0), X[tr].std(0) + 1e-9; A = (X[tr] - mu) / sd
    b = np.linalg.solve(A.T @ A + 100 * np.eye(A.shape[1]), A.T @ (y[tr] - y[tr].mean()))
    tp = A @ b; pred[te] = np.searchsorted(np.sort(tp), (X[te] - mu) / sd @ b) / len(tp)
P["pred"] = pred
P = P.dropna(subset=["pred"])
for a, b in ((0, .1), (.1, .5), (.5, .9), (.9, 1.01)):
    show(f"B. CLV model, predicted percentile {a*100:.0f}-{min(b,1)*100:.0f}", P[(P.pred >= a) & (P.pred < b)])
for nm, m in (("Jan-May", P.month < "2026-06"), ("Jun-Oct", P.month >= "2026-06")):
    show(f"B. top tenth, {nm}", P[m & (P.pred >= .9)])
