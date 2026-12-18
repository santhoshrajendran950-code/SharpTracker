#!/usr/bin/env python3
"""Send lab step 3: PREREG rules on the T-60 corpus, dev (to May 2026) and val (Jun-Oct 2026)."""
import sys, time
import numpy as np, pandas as pd
import lab as L
from lab import OUT


def prepare():
    D = pd.read_pickle(f"{OUT}/corpus.pkl")
    D["kickoff_ts"] = D.kickoff_ts.astype(int); D["t_ts"] = D.t_ts.astype(int)
    for c in ("now", "close", "stake", "entry", "prior_hold", "prior_pnl", "prior_vol"):
        D[c] = pd.to_numeric(D[c], errors="coerce")
    D["won"] = D.won.astype(bool)
    D = L.add_lean(D)
    D = L.records(D[~D.decided.astype(bool)], D)
    D["y"] = L.pl(D.now, D.won); D["fclv"] = (D.close - D.now) * 100
    D["month"] = pd.to_datetime(D.kickoff_ts, unit="s").dt.strftime("%Y-%m")
    D["move"] = (D.now - D.entry) * 100
    ok = (~D.two_sided.astype(bool)) & (~D.decided.astype(bool)) & D.now.between(.05, .95) & D.entry.between(.02, .90)
    gate = ok & (D.prior_hold >= 1.5) & (D.prior_pnl >= 5e4) & (D.prior_vol >= 5e5)
    D["ok"], D["gate"], D["sharp"] = ok, gate, gate & (D.stake >= 2500)
    D["cred"] = ok & (D.stake >= 500) & (D.n >= 50) & (D.z_roi >= 1.645)
    D["ccred"] = ok & (D.stake >= 500) & (D.n >= 50) & (D.t_clv >= 2)
    D["sized"] = D.sharp & (D.prior_hold > 3) & (D.stake > 2 * D.med)
    D["rk"] = D.drop_duplicates(["month", "wallet"]).groupby("month").prior_pnl.rank(ascending=False)
    D["rk"] = D.groupby(["month", "wallet"]).rk.transform("max")
    for m in ("sharp", "cred", "ccred", "sized"):
        D = L.opposite(D, D[m], m)
    D = L.opposite(D, ok & (D.stake >= 2500), "big")
    # money and skill on each lean
    B = D[ok & (D.stake >= 500)].drop_duplicates(["slug", "grp", "tok", "wallet"])
    for nm, w in (("vote", B.edge.fillna(0)), ("vote_usd", B.edge.fillna(0) * B.stake), ("usd", B.stake * (B.stake >= 2500))):
        on = w.groupby([B.slug, B.grp, B.tok]).sum(); tot = on.groupby(level=[0, 1]).sum()
        a = on.reindex(pd.MultiIndex.from_frame(D[["slug", "grp", "tok"]])).fillna(0).to_numpy()
        b = tot.reindex(pd.MultiIndex.from_frame(D[["slug", "grp"]])).fillna(0).to_numpy()
        D[nm] = 2 * a - b; D[nm + "_on"] = a; D[nm + "_tot"] = b
    return D


def rules(D):
    dev = D.month < "2026-06"
    CUR = D.sharp & (D.conv >= 65) & (D.sharp_opp == 0)
    R = {"CUR current rule": CUR}
    R["ALL gated, uncontested"] = D.sharp & (D.sharp_opp == 0)
    R["U1 ignore bet size"] = D.ok & (D.prior_hold >= 5) & (D.prior_pnl >= 5e4) & (D.prior_vol >= 5e5) & (D.stake >= 500) & (D.sharp_opp == 0)
    R["U2 credible ROI"] = D.cred & (D.cred_opp == 0)
    R["U3 credible CLV"] = D.ccred & (D.ccred_opp == 0)
    R["U4 credible ROI and CLV"] = D.cred & D.ccred & (D.cred_opp == 0) & (D.ccred_opp == 0)
    R["U5a credible ROI, inside top 1,100"] = R["U2 credible ROI"] & (D.rk <= 1100)
    R["U5b credible ROI, outside top 1,100"] = R["U2 credible ROI"] & (D.rk > 1100)
    R["U6 2+ credible, none opposite"] = D.cred & (D.cred_on >= 2) & (D.cred_opp == 0)
    n_cur = len(L.plays(D, CUR & dev))
    for nm, c in (("U7 skill vote, no dollars", "vote"), ("U7$ skill vote x dollars", "vote_usd")):
        P = L.plays(D, D.ok & (D.stake >= 500) & dev).sort_values(c, ascending=False)
        R[nm] = D.ok & (D.stake >= 500) & (D[c] >= P[c].iloc[n_cur - 1])
    R["C1 v6 bet"] = D.sized & (D.sized_on >= 2) & (D.sharp_opp == 0) & (D.move > -2)
    R["C2 EXP-034 gate"] = D.sized & (D.sized_on >= 2) & (D.sharp_opp == 0)
    R["C3 price no worse than entry"] = CUR & (D.now <= D.entry + 1e-9)
    R["C4 line 2+ pts toward"] = CUR & (D.move >= 2)
    loser = D.ok & (D.stake >= 500) & (D.n >= 50) & (D.z_roi <= -1.645) & (D.cred_on == 0)
    R["C7 drop negative-CLV wallets"] = CUR & ~(D.t_clv < 0)
    votes = ((D.sharp_opp == 0).astype(int) + (D.z_roi > 0) + (D.t_clv > 0) + (D.stake > 2 * D.med) + (D.move > -.5) + (D.now >= .5))
    R["C9 4+ of 6 votes"] = D.sharp & (votes >= 4)
    share = D.usd_on / D.usd_tot.replace(0, np.nan)
    R["C10a with big-money majority"] = CUR & (share > .5)
    R["C10b against big-money majority"] = CUR & (share <= .5)
    T = {k: L.plays(D, m) for k, m in R.items()}
    P = T["CUR current rule"]
    T["C8 one play per game"] = P.sort_values("stake", ascending=False).drop_duplicates("slug")
    # C6: leagues whose own earlier CUR plays made money, 50+ plays
    P = P.sort_values("kickoff_ts"); keep = []
    for lg, g in P.groupby("league"):
        ko = g.kickoff_ts.to_numpy() + L.SETTLE; j = np.searchsorted(ko, g.t_ts.to_numpy())
        cs = np.concatenate([[0], np.cumsum(g.y)])[j]
        keep.append(g[(j >= 50) & (cs > 0)])
    T["C6 profitable leagues only"] = pd.concat(keep)
    # C5: fade. Price of the other side = 1 - now
    F = L.plays(D, loser).copy()
    F["won"] = ~F.won; F["now"] = 1 - F.now; F["y"] = L.pl(F.now, F.won); F["fclv"] = -F.fclv
    T["C5 fade proven losers"] = F
    return T


if __name__ == "__main__":
    t = time.time()
    D = prepare(); D.to_pickle(f"{OUT}/corpus_feat.pkl")
    T = rules(D); pd.to_pickle(T, f"{OUT}/corpus_rules.pkl")
    print(f"{time.time()-t:.0f}s; credible wallets ever: {D[D.cred].wallet.nunique()}, CLV-credible {D[D.ccred].wallet.nunique()}")
    print(f"{'rule':36}{'set':5}{'n':>6}{'games':>6}{'hit':>6}{'px':>6}{'ROI':>7}  90% CI{'':9}{'CLV':>6} se")
    for k, P in T.items():
        for nm, m in (("dev", P.month < "2026-06"), ("val", P.month >= "2026-06")):
            s = L.summary(P[m])
            print(f"{k if nm=='dev' else '':36}{nm:5}{s['n']:6}{s['games']:6}{s['hit']:6.1f}{s['px']:6.2f}{s['roi']:+7.1f}  [{s['lo']:+.1f}, {s['hi']:+.1f}]  {s['clv']:+.2f} {s['clv_se']:.2f}")
