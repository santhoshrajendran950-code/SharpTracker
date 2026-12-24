#!/usr/bin/env python3
"""CLV lab engine: point-in-time bettor ratings per segment, and the persistence test.
Imported by the step scripts. Data (PRIVATE): ~/nl-research/clvlab/bets.pkl"""
import os
import numpy as np, pandas as pd

OUT = os.path.expanduser("~/nl-research/clvlab")
DEV_END, VAL_END, HOLD_END = (int(pd.Timestamp(x, tz="UTC").timestamp()) for x in ("2026-03-01", "2026-07-01", "2026-11-01"))
T0 = 1.7e9
BIG = 1e8
MONTH = 30 * 86400


def load():
    B = pd.read_pickle(f"{OUT}/bets.pkl")
    ok = B.close.between(0.02, 0.98) & B.price.between(0.05, 0.95) & ~B.two_sided & B.clv.notna()
    B = B[ok].copy()
    B["clv"] = B.clv.clip(-1, 3)
    B = B.sort_values("t0").reset_index(drop=True)
    # stake relative to the wallet's own average stake BEFORE this bet (expanding, all sports)
    g = B.groupby("wallet").usd
    prev_sum, prev_n = g.cumsum() - B.usd, g.cumcount()
    avg = (prev_sum / prev_n).where(prev_n > 0)
    B["rel"] = (B.usd / avg).fillna(1.0)
    B["n_prior_all"] = prev_n
    B["fav"] = np.where(B.price >= 0.5, "fav", "dog")
    B["hrs"] = pd.cut(B.mins_pre / 60, [-1, 1, 6, 24, 1e9], labels=["<1h", "1-6h", "6-24h", "24h+"]).astype(str)
    B["period"] = np.select([B.kick < DEV_END, B.kick < VAL_END, B.kick < HOLD_END], ["dev", "val", "hold"], "later")
    return B


WEIGHTS = {
    "equal": lambda r, u: np.ones_like(r),
    "linear": lambda r, u: np.minimum(r, 10),
    "sqrt": lambda r, u: np.sqrt(r),
    "log": lambda r, u: np.log2(1 + r),
    "capped": lambda r, u: np.clip(r, 0.25, 4),
    "dollars": lambda r, u: u / 1000,
}

LEVELS = {
    "all": [],
    "league": ["league"],
    "league_mtype": ["league", "mtype"],
    "league_mtype_fav": ["league", "mtype", "fav"],
    "league_mtype_hrs": ["league", "mtype", "hrs"],
    "league_mtype_fav_hrs": ["league", "mtype", "fav", "hrs"],
}


def pit(B, cols, w, window=None):
    """For each bet: (sum w, sum w*clv, sum w^2, sum w*clv^2, n) over the same wallet's
    earlier bets in the same segment whose game kicked off before this bet's first fill.
    window (seconds): only bets that kicked off in [t0 - window, t0)."""
    key = pd.Series(list(zip(B.wallet, *[B[c] for c in cols]))) if cols else B.wallet
    gid = pd.factorize(key)[0].astype(np.float64)
    add_k = gid * BIG + (B.kick.values - T0)
    o = np.argsort(add_k, kind="stable")
    ak = add_k[o]
    x = B.clv.values[o]
    ww = w[o]
    cs = [np.concatenate([[0], np.cumsum(v)]) for v in (ww, ww * x, ww * ww, ww * x * x, np.ones_like(x))]
    q_hi = np.searchsorted(ak, gid * BIG + (B.t0.values - T0), side="left")
    lo_t = (B.t0.values - window - T0) if window else np.full(len(B), -BIG / 2)
    q_lo = np.searchsorted(ak, gid * BIG + lo_t, side="left")
    return [c[q_hi] - c[q_lo] for c in cs]


def score(stats, k):
    sw, swx, sww, swxx, n = stats
    with np.errstate(invalid="ignore", divide="ignore"):
        m = swx / sw
        neff = sw ** 2 / sww
        var = np.maximum(swxx / sw - m ** 2, 1e-6)
        t = m / np.sqrt(var / neff)
    m, neff, t = (np.nan_to_num(v) for v in (m, neff, t))
    return m * neff / (neff + k), neff, t, n


def boot_diff(y, top, wallet, reps=300, seed=0):
    """top-minus-rest mean, 90% interval resampled by wallet."""
    d = pd.DataFrame({"y": y, "t": top.astype(int), "w": wallet})
    a = d.groupby("w").apply(lambda g: pd.Series({"st": g.y[g.t == 1].sum(), "nt": (g.t == 1).sum(),
                                                 "sr": g.y[g.t == 0].sum(), "nr": (g.t == 0).sum()}),
                             include_groups=False).values
    est = a[:, 0].sum() / max(a[:, 1].sum(), 1) - a[:, 2].sum() / max(a[:, 3].sum(), 1)
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(reps):
        s = a[rng.integers(0, len(a), len(a))].sum(0)
        out.append(s[0] / max(s[1], 1) - s[2] / max(s[3], 1))
    return est, *np.percentile(out, [5, 95])
