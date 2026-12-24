#!/usr/bin/env python3
"""Q1 follow-ups (period given as argv, default dev), all on one common bet set:
(a) granularity compared on the same bets, plus a hierarchy (fine segment shrunk toward its parent);
(b) does last month add to all time; (c) within good bettors, are their bigger-than-usual
bets better; (d) persistence by league."""
import sys
import numpy as np, pandas as pd
import lab

per = sys.argv[1] if len(sys.argv) > 1 else "dev"
B = lab.load()
w = np.ones(len(B))
K = 30
S = {}
for ln, cols in lab.LEVELS.items():
    S[ln] = lab.score(lab.pit(B, cols, w), K)
    S[ln + "_m"] = lab.score(lab.pit(B, cols, w, window=lab.MONTH), K)


def hier(chain):
    """shrink each level toward the one above: est_l = (neff_l*m_l + K*est_parent)/(neff_l+K)"""
    est = np.zeros(len(B))
    for ln in chain:
        s, neff, t, n = S[ln]
        m = np.where(neff > 0, s * (neff + K) / np.maximum(neff, 1e-9), 0)  # unshrunk mean
        est = (neff * m + K * est) / (neff + K)
    return est


H = {"hier_league_mtype": hier(["all", "league", "league_mtype"]),
     "hier_fav_hrs": hier(["all", "league", "league_mtype", "league_mtype_fav", "league_mtype_fav_hrs"])}
m = (B.period.values == per) & (S["all"][3] >= 10)
y = B.clv.values[m]


def rk(a):
    return pd.Series(a).rank().values


def summ(name, sc):
    sc = sc[m]
    top = sc >= np.quantile(sc, 0.9)
    return dict(rating=name, rho=np.corrcoef(rk(sc), rk(y))[0, 1], top10=y[top].mean(), rest=y[~top].mean())


rows = [summ(ln, S[ln][0]) for ln in lab.LEVELS] + [summ(k, v) for k, v in H.items()]
rows += [summ("last_month_all", S["all_m"][0]), summ("last_month_league", S["league_m"][0])]
print(f"(a) {per}, {m.sum()} bets by bettors with 10+ prior bets; same bets for every row")
print(pd.DataFrame(rows).round(4).to_string(index=False))

# (b) last month on top of all time: within all-time deciles, split by last month above/below 0
a = S["all"][0][m]; lm = S["all_m"][0][m]; lmn = S["all_m"][3][m]
dec = pd.qcut(rk(a), 10, labels=False)
d = pd.DataFrame({"dec": dec, "y": y, "lm": np.where(lmn < 5, "few", np.where(lm > 0, "hot", "cold"))})
print("\n(b) bet CLV by all-time decile (9 = best) and last 30 days (few = <5 bets)")
print(d.pivot_table(index="dec", columns="lm", values="y", aggfunc="mean").round(4).to_string())
print(d.pivot_table(index="dec", columns="lm", values="y", aggfunc="size").to_string())

# (c) relative stake among top-decile bettors
top = a >= np.quantile(a, 0.9)
rel = B.rel.values[m]
d = pd.DataFrame({"y": y[top], "rel": pd.cut(rel[top], [0, 0.5, 1, 2, 4, 1e9])})
print("\n(c) top-decile bettors: CLV by stake / own average")
print(d.groupby("rel", observed=True).y.agg(["size", "mean"]).round(4).to_string())
d = pd.DataFrame({"y": y, "rel": pd.cut(rel, [0, 0.5, 1, 2, 4, 1e9])})
print("all rated bettors:")
print(d.groupby("rel", observed=True).y.agg(["size", "mean"]).round(4).to_string())

# (d) by league, all-time level-league rating
L = B.league.values[m]
print("\n(d) by league: rank corr and top-decile vs rest (league rating)")
r = []
for lg in np.unique(L):
    i = L == lg
    if i.sum() < 500:
        continue
    sc = S["league"][0][m][i]; yy = y[i]
    tp = sc >= np.quantile(sc, 0.9)
    r.append(dict(league=lg, n=i.sum(), rho=np.corrcoef(rk(sc), rk(yy))[0, 1], top10=yy[tp].mean(), rest=yy[~tp].mean()))
print(pd.DataFrame(r).round(4).to_string(index=False))
