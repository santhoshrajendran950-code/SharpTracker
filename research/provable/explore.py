#!/usr/bin/env python3
"""EXPLORATORY (not pre-registered): split every bet into pregame (first entry before the
gamma kickoff) or live, then (1) the pre-registered rules' test ROI on each kind, and
(2) the same three rules re-run on pregame bets only. Writes explore.json"""
import json, os
import numpy as np, pandas as pd
import pv
import analyze as A

if __name__ == "__main__":
    B = A.load()
    K = json.load(open(os.path.join(pv.OUT, "kickoffs.json")))
    k = pd.to_datetime(B.event.map(K), utc=True, errors="coerce")
    B["kick"] = (k - pd.Timestamp(0, tz="UTC")) / pd.Timedelta(seconds=1)
    known = B.kick.notna() & (B.first_entry_at > 0)
    B["live"] = np.where(known, (B.first_entry_at >= B.kick).astype(float), np.nan)
    out = {"kick_known": float(known.mean()), "live_share_all": float(B.live.mean())}
    res, X, SF, ST, R = A.run_split(B, "main", "2026-01-01", "2026-12-20", do_luck=False)
    T = X[X.period == "test"]
    out["by_kind"] = {}
    for rk, sel in R.items():
        act = pd.Index(sel).intersection(ST.index)
        oth = ST.index.difference(pd.Index(sel))
        row = {}
        for kind, m in (("pregame", T.live == 0), ("live", T.live == 1)):
            Tk = T[m]
            s, lo, hi, _ = A.boot_mean(Tk, act, col="adj")
            o, *_ = A.boot_mean(Tk, oth, col="adj", seed=45)
            r_, *_ = A.boot_mean(Tk, act, col="r")
            row[kind] = {"bets": int(Tk.wallet.isin(act).sum()), "roi": r_, "adj": s, "adj_lo": lo, "adj_hi": hi,
                         "others_adj": o}
        row["sel_live_share"] = float(T[T.wallet.isin(act)].live.mean())
        out["by_kind"][rk] = row
    out["others_live_share"] = float(T[~T.wallet.isin(set().union(*map(set, R.values())))].live.mean())
    P = B[B.live == 0].copy()
    pre, *_ = A.run_split(P, "pregame_only", "2026-01-01", "2026-12-20", do_luck=True)
    out["pregame_only"] = pre
    json.dump(A.jsonable(out), open(os.path.join(pv.OUT, "explore.json"), "w"), indent=1)
    print(json.dumps(A.jsonable(out), indent=1))
