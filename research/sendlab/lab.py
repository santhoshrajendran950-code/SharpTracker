"""Send lab core: play tables, point-in-time wallet records, rules, grading (EXP-042).
Rules and constants are the ones fixed in PREREG.md."""
import os, re
import numpy as np, pandas as pd

OUT = os.path.expanduser("~/nl-research/sendlab")
VIG, SETTLE = 0.015, 4 * 3600          # a result counts as known 4h after kickoff
TAU = 0.03                             # prior sd of a wallet's true edge, for shrinkage
OU = re.compile(r"O/U|Total", re.I); PER = re.compile(r"^(\dH|\dQ)\s")


def lean(mkt, side):
    """production check._lean: (group, token)."""
    s = (side or "").strip().lower(); m = PER.match(mkt or ""); per = m.group(1) if m else ""
    if s in ("over", "under") or OU.search(mkt or ""):
        return per + "total", s
    if s in ("yes", "no"):
        return per + "prop:" + (mkt or ""), s
    return per + "side", s


def add_lean(D):
    u = D[["market", "side"]].drop_duplicates()
    L = [lean(m, s) for m, s in zip(u.market, u.side)]
    u = u.assign(grp=[x[0] for x in L], tok=[x[1] for x in L])
    return D.merge(u, on=["market", "side"], how="left")


def records(R, Q):
    """R: graded positions (wallet, slug, kickoff_ts, entry, now, close, won, stake).
    Q: rows with wallet, t_ts. Adds n, z_roi, t_clv, edge (shrunk), med stake, all from
    games that kicked off SETTLE before t_ts; legs of one game count once."""
    R = R[(R.stake.isna() | (R.stake >= 250)) & R.entry.between(.02, .98)]
    e = R.entry.to_numpy()
    R = R.assign(r=R.won.to_numpy(float) - e, v=e * (1 - e), c=(R.close - R.entry) * 100)
    G = R.groupby(["wallet", "slug"], sort=False).agg(ko=("kickoff_ts", "first"), r=("r", "mean"), v=("v", "mean"),
                                                     c=("c", "mean"), st=("stake", "median")).reset_index()
    G = G.sort_values(["wallet", "ko"], kind="stable")
    cols = {k: np.full(len(Q), np.nan) for k in ("z_roi", "t_clv", "edge", "med")}
    cols["n"] = np.zeros(len(Q))
    pos = Q.groupby("wallet", sort=False).indices
    t = Q.t_ts.to_numpy()
    for w, g in G.groupby("wallet", sort=False):
        ix = pos.get(w)
        if ix is None:
            continue
        ko = g.ko.to_numpy() + SETTLE
        j = np.searchsorted(ko, t[ix], side="left")           # games strictly before
        c = g.c.to_numpy(); ok = ~np.isnan(c); c0 = np.where(ok, c, 0)
        cs = lambda x: np.concatenate([[0], np.cumsum(x)])[j]
        r, v, cn, cc, c2 = cs(g.r.to_numpy()), cs(g.v.to_numpy()), cs(ok), cs(c0), cs(c0 ** 2)
        cols["n"][ix] = j
        with np.errstate(all="ignore"):
            cols["z_roi"][ix] = np.where(j > 0, r / np.sqrt(v), np.nan)
            mean = cc / cn; sd = np.sqrt(np.maximum(c2 / cn - mean ** 2, 1e-6))
            cols["t_clv"][ix] = np.where(cn > 4, mean / sd * np.sqrt(cn), np.nan)
            cols["edge"][ix] = np.where(j > 0, (r / j) * TAU ** 2 / (TAU ** 2 + v / j ** 2), 0.0)
        st = g.st.to_numpy()
        if not np.isnan(st).all():
            for a in np.unique(j):
                if a >= 10:
                    cols["med"][ix[j == a]] = np.nanmedian(st[:a])
    return Q.assign(**cols)


def opposite(D, mask, name):
    """Count distinct masked wallets on this lean (name_on) and on other tokens (name_opp)."""
    S = D[mask].drop_duplicates(["slug", "grp", "tok", "wallet"])
    on = S.groupby(["slug", "grp", "tok"]).size()
    tot = on.groupby(level=[0, 1]).sum()
    a = on.reindex(pd.MultiIndex.from_frame(D[["slug", "grp", "tok"]])).fillna(0).to_numpy()
    b = tot.reindex(pd.MultiIndex.from_frame(D[["slug", "grp"]])).fillna(0).to_numpy()
    D[name + "_on"], D[name + "_opp"] = a, b - a
    return D


def pl(price, won):
    q = np.minimum(.99, price + VIG)
    return np.where(won, (1 - q) / q, -1.0)


def plays(D, mask):
    """Rows passing a rule -> one row per (slug, market, side), headline = largest stake."""
    P = D[mask].sort_values("stake", ascending=False, na_position="last").drop_duplicates(["slug", "market", "side"])
    return P


def boot(P, col="y", B=2000, seed=7):
    """Game-clustered bootstrap draws of the mean."""
    g = P.groupby("slug")[col].agg(["sum", "count"]).to_numpy(float)
    if len(g) < 5:
        return np.full(B, np.nan)
    ix = np.random.default_rng(seed).integers(0, len(g), (B, len(g)))
    s = g[ix].sum(1)
    return s[:, 0] / s[:, 1]


def summary(P):
    if not len(P):
        return dict(n=0, games=0, hit=np.nan, px=np.nan, roi=np.nan, lo=np.nan, hi=np.nan, clv=np.nan, clv_se=np.nan)
    b = boot(P); c = P.dropna(subset=["fclv"]); cb = boot(c, "fclv") if len(c) else [np.nan]
    return dict(n=len(P), games=P.slug.nunique(), hit=P.won.mean() * 100, px=P.now.mean(), roi=P.y.mean() * 100,
                lo=np.nanpercentile(b, 5) * 100, hi=np.nanpercentile(b, 95) * 100,
                clv=c.fclv.mean(), clv_se=np.nanstd(cb))
