#!/usr/bin/env python3
"""Steps 4-7: formation/test split, the three pre-registered rules, luck baseline,
persistence, candidates. Reads bets.pkl. Writes results.json (+ prints tables)."""
import json, os, sys
import numpy as np, pandas as pd
import pv

BAND = 0.05
RNG_SEED = 44


def load():
    B = pd.read_pickle(os.path.join(pv.OUT, "bets.pkl"))
    B = B[B.keep & ~B.mm].copy()
    B["band"] = np.floor(B.p / BAND).astype(int)
    B["sd"] = np.sqrt((1 - B.p) / B.p)
    return B


def periods(B, cut, test_end, form_start=None):
    per = np.where(B.gdate < cut, "form", np.where(B.gdate <= test_end, "test", "out"))
    if form_start is not None:
        per = np.where(B.gdate < form_start, "out", per)
    X = B.assign(period=per)
    X = X[X.period != "out"].copy()
    bm = X.groupby(["period", "band"]).r.mean().rename("bm")
    X = X.join(bm, on=["period", "band"])
    X["adj"] = X.r - X.bm
    return X


def zstat(X, rcol="r"):
    g = X.groupby(["wallet", "game"]).agg(R=(rcol, "sum"), S=("sd", "sum"))
    g["V"] = g.S ** 2
    w = g.groupby("wallet").agg(R=("R", "sum"), V=("V", "sum"), games=("R", "size"))
    return w.R / np.sqrt(w.V), w.games


def wstats(X):
    s = X.groupby("wallet").agg(bets=("r", "size"), roi=("r", "mean"), adj=("adj", "mean"), adj_sum=("adj", "sum"),
                                cost=("cost", "sum"))
    z, games = zstat(X)
    s["z"], s["games"] = z, games
    return s


def halves_ok(F):
    F = F.sort_values(["wallet", "gdate", "token"])
    i = F.groupby("wallet").cumcount()
    n = F.groupby("wallet").r.transform("size")
    h = np.where(i < n / 2, 1, 2)
    a = F.assign(h=h).groupby(["wallet", "h"]).adj.mean().unstack()
    return (a[1] > 0) & (a[2] > 0)


def boot_mean(T, wallets, reps=1000, seed=RNG_SEED, col="r"):
    """pooled per-bet mean over the wallets' bets; bootstrap by wallet."""
    g = T[T.wallet.isin(wallets)].groupby("wallet")[col].agg(["sum", "size"])
    if g.empty:
        return np.nan, np.nan, np.nan, None
    a = g.values
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(a), (reps, len(a)))
    s = a[idx].sum(1)
    bs = s[:, 0] / s[:, 1]
    return a[:, 0].sum() / a[:, 1].sum(), *np.percentile(bs, [5, 95]), bs


def rules(F, S):
    out = {}
    out["a"] = S.index[(S.bets >= 35) & (S.z >= 2)]
    big = S[S.bets >= 100]
    shr = big.adj_sum / (big.bets + 100)
    out["b"] = shr.index[shr >= shr.quantile(0.98)] if len(shr) else shr.index
    S35 = S[S.bets >= 35]
    ok = halves_ok(F[F.wallet.isin(S35.index)])
    out["c"] = ok.index[ok]
    return out


def luck(F, reps=200, seed=RNG_SEED, chunk=20):
    """fair-price null: each bet wins with prob p; one shared U per market (cid) so the two
    outcomes of a market never both win. Counts wallets (35+ bets) with z>=2 and z>=3."""
    S = F.groupby("wallet").r.size()
    F = F[F.wallet.isin(S.index[S >= 35])].copy()
    cid_i = pd.factorize(F.cid)[0]
    gkey = pd.factorize(F.wallet + "|" + F.game)[0]
    wkey = pd.factorize(F.wallet)[0]
    p = F.p.values
    o0 = (F.outcome_index.values == 0)
    gsd = np.bincount(gkey, weights=F.sd.values)
    gw = pd.Series(wkey).groupby(gkey).first().values
    V = np.bincount(gw, weights=gsd ** 2)
    rng = np.random.default_rng(seed)
    c2, c3 = [], []
    for _ in range(0, reps, chunk):
        U = rng.random((chunk, cid_i.max() + 1))[:, cid_i]
        win = np.where(o0, U < p, U > 1 - p)
        r = np.where(win, 1 / p - 1, -1.0)
        for k in range(chunk):
            R = np.bincount(wkey, weights=r[k])
            z = R / np.sqrt(V)
            c2.append(int((z >= 2).sum())), c3.append(int((z >= 3).sum()))
    return np.array(c2), np.array(c3), len(V)


def run_split(B, name, cut, test_end, form_start=None, do_luck=True):
    X = periods(B, cut, test_end, form_start)
    F, T = X[X.period == "form"], X[X.period == "test"]
    SF, ST = wstats(F), wstats(T)
    res = {"split": name, "cut": cut, "test_end": test_end,
           "form_bets": len(F), "form_wallets": len(SF), "form_wallets_35": int((SF.bets >= 35).sum()),
           "form_wallets_100": int((SF.bets >= 100).sum()), "test_bets": len(T), "test_wallets": len(ST),
           "form_mean_r": F.r.mean(), "test_mean_r": T.r.mean(), "rules": {}}
    R = rules(F, SF)
    for k, sel in R.items():
        sel = pd.Index(sel)
        active = sel.intersection(ST.index)
        others = ST.index.difference(sel)
        o35 = others.intersection(SF.index[SF.bets >= 35])
        row = {"selected": len(sel), "bet_in_test": len(active), "quit": len(sel) - len(active),
               "form_roi": F[F.wallet.isin(sel)].r.mean(), "form_adj": F[F.wallet.isin(sel)].adj.mean()}
        for col in ("r", "adj", "r_net"):
            m, lo, hi, bs = boot_mean(T, active, col=col)
            mo, loo, hio, bso = boot_mean(T, others, col=col, seed=RNG_SEED + 1)
            m35, *_ = boot_mean(T, o35, col=col, seed=RNG_SEED + 2)
            d = (bs - bso) if bs is not None else None
            row[col] = {"sel": m, "sel_lo": lo, "sel_hi": hi, "oth": mo, "oth_lo": loo, "oth_hi": hio,
                        "oth35": m35, "diff": (m - mo) if bs is not None else np.nan,
                        "diff_lo": np.percentile(d, 5) if d is not None else np.nan,
                        "diff_hi": np.percentile(d, 95) if d is not None else np.nan}
        row["test_bets"] = int(T.wallet.isin(active).sum())
        tz = ST.z.reindex(active)
        row["test_z_ge2"] = int((tz >= 2).sum())
        row["test_roi_pos"] = int((ST.roi.reindex(active) > 0).sum())
        # exploratory (not pre-registered): concentration checks
        row["x_test_adj_pos"] = int((ST.adj.reindex(active) > 0).sum())
        row["x_median_wallet_adj"] = float(ST.adj.reindex(active).median()) if len(active) else np.nan
        if len(active) > 1:
            heavy = ST.bets.reindex(active).idxmax()
            row["x_heaviest_share"] = float(ST.bets[heavy] / row["test_bets"])
            row["x_adj_without_heaviest"] = float(T[T.wallet.isin(active.drop(heavy))].adj.mean())
            Ta = T[T.wallet.isin(active)]
            row["x_adj_wallet_equal"] = float(Ta.groupby("wallet").adj.mean().mean())
        res["rules"][k] = row
    if do_luck:
        c2, c3, nw = luck(F)
        S35 = SF[SF.bets >= 35]
        real2, real3 = int((S35.z >= 2).sum()), int((S35.z >= 3).sum())
        z3 = S35.index[S35.z >= 3]
        a3 = z3.intersection(ST.index)
        res["luck"] = {"wallets_35": nw, "real_z2": real2, "real_z3": real3,
                       "sim_z2_mean": c2.mean(), "sim_z2_p95": float(np.percentile(c2, 95)), "sim_z2_max": int(c2.max()),
                       "sim_z3_mean": c3.mean(), "sim_z3_p95": float(np.percentile(c3, 95)), "sim_z3_max": int(c3.max()),
                       "z3_bet_in_test": len(a3), "z3_test_z2": int((ST.z.reindex(a3) >= 2).sum()),
                       "z3_test_roi_pos": int((ST.roi.reindex(a3) > 0).sum()),
                       "z3_test_pooled_roi": boot_mean(T, a3)[0] if len(a3) else np.nan,
                       "z3_test_pooled_adj": boot_mean(T, a3, col="adj")[0] if len(a3) else np.nan}
    both = SF[SF.bets >= 35].index.intersection(ST[ST.bets >= 35].index)
    a, b = SF.adj.reindex(both), ST.adj.reindex(both)
    rho = a.rank().corr(b.rank())
    rng = np.random.default_rng(RNG_SEED)
    bs = []
    for _ in range(1000):
        i = rng.integers(0, len(both), len(both))
        bs.append(pd.Series(a.values[i]).rank().corr(pd.Series(b.values[i]).rank()))
    res["persist"] = {"n": len(both), "rho": rho, "lo": float(np.nanpercentile(bs, 5)), "hi": float(np.nanpercentile(bs, 95)),
                      "rho_raw_roi": SF.roi.reindex(both).rank().corr(ST.roi.reindex(both).rank())}
    return res, X, SF, ST, R


def candidates(X, SF, ST, R, n=15):
    sel = pd.Index(sorted(set().union(*[set(v) for v in R.values()])))
    act = sel.intersection(ST.index)
    T = X[X.period == "test"]
    top_lg = T.groupby("wallet").league.agg(lambda s: s.value_counts().index[0])
    C = pd.DataFrame({"rules": [",".join(k for k, v in R.items() if w in set(v)) for w in act]}, index=act)
    C["test_bets"], C["test_games"], C["test_roi"], C["test_adj"], C["test_z"] = (
        ST.bets.reindex(act), ST.games.reindex(act), ST.roi.reindex(act), ST.adj.reindex(act), ST.z.reindex(act))
    C["form_bets"], C["form_roi"], C["form_z"] = SF.bets.reindex(act), SF.roi.reindex(act), SF.z.reindex(act)
    C["top_league"] = top_lg.reindex(act)
    C["test_median_stake"] = T.groupby("wallet").cost.median().reindex(act)
    return C.sort_values("test_z", ascending=False).head(n)


def jsonable(o):
    if isinstance(o, dict):
        return {k: jsonable(v) for k, v in o.items()}
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating, float)):
        return None if np.isnan(o) else round(float(o), 5)
    return o


if __name__ == "__main__":
    B = load()
    print(f"kept bets {len(B)}, wallets {B.wallet.nunique()}, dates {B.gdate.min().date()}..{B.gdate.max().date()}")
    main, X, SF, ST, R = run_split(B, "main", "2026-01-01", "2026-12-20")
    C = candidates(X, SF, ST, R)
    C.to_pickle(os.path.join(pv.OUT, "candidates.pkl"))
    out = {"main": main}
    early = int((B.gdate < "2025-07-01").groupby(B.wallet).sum().ge(35).sum())
    out["early_wallets_35"] = early
    if early >= 200:
        out["second"] = run_split(B, "second", "2025-07-01", "2025-12-31")[0]
    json.dump(jsonable(out), open(os.path.join(pv.OUT, "results.json"), "w"), indent=1)
    print(json.dumps(jsonable(out), indent=1))
    print(C.assign(wallet=[pv.mask(w) for w in C.index]).to_string())
