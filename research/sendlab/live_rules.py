#!/usr/bin/env python3
"""Send lab step 5: the actual emails graded, then PREREG rules on the holdout (Nov 4 on).

Differences from the corpus, forced by what the live logs hold:
  - CUR is the real email, at the first price after it was sent.
  - seen-position rules (U2-U6, C5) have no stake: 'stake >= $500' becomes the sweep's own
    $1,000 floor, entry = first price after the sweep first saw it. Priced at T-60, as in the corpus.
  - the live pool IS the top 1,100, so U5 (outside the pool) cannot be tested live.
  - C10 uses pool head-count instead of dollars. C1/C2 need two sized sharps: see the shadow log.
"""
import json, sys
import numpy as np, pandas as pd
import lab as L
from lab import OUT
from live import HOLD0
from reality import check


def line(nm, P):
    P = P.dropna(subset=["y"]); s = L.summary(P)
    w = int((P.won == 1).sum())
    print(f"{nm:44}{s['n']:5}{s['games']:6}  {w}-{s['n']-w:<5}{s['px']:5.2f}{s['roi']:+7.1f} [{s['lo']:+.1f}, {s['hi']:+.1f}]".ljust(92)
          + f"CLV {s['clv']:+.2f} se {s['clv_se']:.2f}   {P.y.sum():+.1f}u")


def build():
    X = pd.read_pickle(f"{OUT}/live.pkl"); S, G, N = X["sends"], X["sig"], X["seen"]
    S = S.dropna(subset=["y"]).sort_values("t").drop_duplicates(["slug", "market", "side"])
    # user name -> wallet, by the plays both logs saw
    m = G[["user", "slug", "market", "side"]].merge(N[["wallet", "slug", "market", "side"]], on=["slug", "market", "side"])
    c = m.groupby(["user", "wallet"]).size().sort_values(ascending=False).reset_index(name="k")
    tot = G.merge(N[["slug", "market", "side"]].drop_duplicates()).groupby("user").size()
    c["share"] = c.k / c.user.map(tot); c = c.drop_duplicates("user"); u2w = c[(c.share >= .8) & (c.k >= 2)].set_index("user").wallet
    print(f"names tied to a wallet: {len(u2w)} of {G.user.nunique()}, covering {S.user.isin(u2w.index).mean()*100:.0f}% of emailed plays")
    # wallet history = corpus + live positions, each counted only after its game
    C = pd.read_pickle(f"{OUT}/corpus.pkl"); C = C[~C.decided.astype(bool)]
    H = N.dropna(subset=["won"]).assign(entry=lambda d: np.where(d.t > 0, d.first_px, np.nan), stake=np.nan).dropna(subset=["entry"])
    cols = ["wallet", "slug", "kickoff_ts", "entry", "close", "won", "stake"]
    R = pd.concat([C[cols].astype({"won": float}), H[~H.slug.isin(set(C.slug))][cols]], ignore_index=True)
    N = N.dropna(subset=["y"]); N = N[(N.t <= N.kickoff_ts - 3600) & N.now.between(.05, .95)].copy()
    two = N.groupby(["wallet", "slug", "grp"]).tok.nunique().rename("ntok").reset_index()
    N = N.merge(two, on=["wallet", "slug", "grp"]); N = N[N.ntok == 1].reset_index(drop=True)
    N["t_ts"] = N.kickoff_ts - 3600; N["stake"] = np.nan; N = L.records(R, N)
    for nm, k in (("cred", (N.n >= 50) & (N.z_roi >= 1.645)), ("ccred", (N.n >= 50) & (N.t_clv >= 2)), ("any", N.n >= 0)):
        N[nm] = k; N = L.opposite(N, k, nm)
    v = N.drop_duplicates(["slug", "grp", "tok", "wallet"]); on = v.edge.fillna(0).groupby([v.slug, v.grp, v.tok]).sum(); t = on.groupby(level=[0, 1]).sum()
    N["vote"] = 2 * on.reindex(pd.MultiIndex.from_frame(N[["slug", "grp", "tok"]])).fillna(0).to_numpy() - t.reindex(pd.MultiIndex.from_frame(N[["slug", "grp"]])).fillna(0).to_numpy()
    S["wallet"] = S.user.map(u2w); S["t_ts"] = S.t; S = L.records(R, S.reset_index(drop=True))
    G["wallet"] = G.user.map(u2w); G["t_ts"] = G.t; G = L.records(R, G.reset_index(drop=True))
    return S, G, N


def rules(S, G, N):
    h = S[S.t >= HOLD0].copy(); g = G[(G.t >= HOLD0)].dropna(subset=["y"]); N = N[N.kickoff_ts >= HOLD0]
    pick = lambda m, D=N: D[m].drop_duplicates(["slug", "market", "side"])
    T = {"CUR current rule": h, "ALL logged signals, uncontested": pick(g.opposed.fillna(0) == 0, g)}
    T["U1 hold >= 5%, bet size ignored"] = pick((g.hold >= 5) & (g.opposed.fillna(0) == 0), g)
    T["U2 credible ROI"] = pick(N.cred & (N.cred_opp == 0)); T["U3 credible CLV"] = pick(N.ccred & (N.ccred_opp == 0))
    T["U4 credible ROI and CLV"] = pick(N.cred & N.ccred & (N.cred_opp == 0) & (N.ccred_opp == 0))
    T["U6 2+ credible, none opposite"] = pick(N.cred & (N.cred_on >= 2) & (N.cred_opp == 0))
    V = N.drop_duplicates(["slug", "market", "side"]).sort_values("vote", ascending=False)
    T["U7 skill vote, no dollars"] = V.head(len(h))
    T["C3 price no worse than entry"] = h[h.now <= h.entry + 1e-9]; T["C4 line 2+ pts toward"] = h[h.now - h.entry >= .02]
    F = pick((N.n >= 50) & (N.z_roi <= -1.645) & (N.cred_on == 0)).copy()
    F["won"] = 1 - F.won; F["now"] = 1 - F.now; F["y"] = L.pl(F.now, F.won == 1); F["fclv"] = -F.fclv; T["C5 fade proven losers"] = F
    keep = []
    for lg, q in S.sort_values("kickoff_ts").groupby("league"):
        j = np.searchsorted(q.kickoff_ts.to_numpy() + L.SETTLE, q.t.to_numpy()); cs = np.concatenate([[0], np.cumsum(q.y)])[j]; keep.append(q[(j >= 50) & (cs > 0)])
    k = pd.concat(keep); T["C6 profitable leagues only"] = k[k.t >= HOLD0]
    T["C7 drop negative-CLV wallets"] = h[~(h.t_clv < 0)]
    T["C8 one play per game"] = h.sort_values("stake", ascending=False).drop_duplicates("slug")
    A = N.drop_duplicates(["slug", "grp", "tok"]).set_index(["slug", "grp", "tok"])
    ix = pd.MultiIndex.from_frame(h[["slug", "grp", "tok"]]); d = (A.any_on - A.any_opp).reindex(ix).to_numpy()
    T["C10a with the pool's head-count"] = h[d > 0]; T["C10b against the pool's head-count"] = h[d <= 0]
    return T


if __name__ == "__main__":
    S, G, N = build(); pd.to_pickle((S, G, N), f"{OUT}/live_feat.pkl")
    mo = pd.to_datetime(S.t, unit="s", utc=True).dt.tz_convert("America/New_York").dt.strftime("%Y-%m")
    print("\n== What was emailed, at the price right after the email + 1.5 pts"); line("every emailed play", S)
    for m in sorted(mo.unique()):
        line("  " + m, S[mo == m])
    for lg in S.league.value_counts().index[:8]:
        line("  " + lg, S[S.league == lg])
    for a, b in ((60, 70), (70, 80), (80, 90), (90, 101)):
        line(f"  score {a}-{b-1 if b < 101 else 100}", S[(S.conv >= a) & (S.conv < b)])
    for nm, k in (("bet < $10K", S.stake < 1e4), ("$10-50K", S.stake.between(1e4, 5e4)), ("$50K+", S.stake > 5e4), ("price < 0.40", S.now < .4), ("0.40-0.60", S.now.between(.4, .6)), ("> 0.60", S.now > .6)):
        line("  " + nm, S[k])
    top = S.user.value_counts().head(3).index; line("  three most-emailed traders", S[S.user.isin(top)]); line("  everyone else", S[~S.user.isin(top)])
    T = rules(S, G, N); pd.to_pickle(T, f"{OUT}/live_rules.pkl")
    print("\n== Holdout, Nov 4 on")
    for k, P in T.items():
        line(k, P)
    print(); check(T, min_n=30)
