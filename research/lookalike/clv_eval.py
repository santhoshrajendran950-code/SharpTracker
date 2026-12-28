#!/usr/bin/env python3
"""Closing-line value for shortlisted wallets from eval_bets.pkl: up to N most recent soccer
pregame bets each; close = price at kickoff; drops closes outside 0.03-0.97 (bad kickoff times).
Writes clv_eval.pkl (PRIVATE)."""
import os, sys
from concurrent.futures import ThreadPoolExecutor
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(__file__))
import clvlib
D = os.path.expanduser("~/nl-research/getsonbase")
if __name__ == "__main__":
    pre = sys.argv[1].split(","); N = int(sys.argv[2]) if len(sys.argv) > 2 else 120
    B = pd.read_pickle(D + "/eval_bets.pkl")
    Q = B[B.wallet.str[:8].isin(pre) & B.soccer & B.pre].copy()
    Q["kick"] = Q.first_entry_at + Q.lead * 60
    Q = Q.sort_values("kick").groupby("wallet").tail(N)
    with ThreadPoolExecutor(6) as ex:
        c = pd.to_numeric(pd.Series(list(ex.map(lambda a: clvlib.price_at(*a), zip(Q.token_id, Q.kick))), index=Q.index), errors="coerce")
    Q["close"] = c; Q["clv"] = (c / Q.p - 1).where(c.between(0.03, 0.97))
    p = D + "/clv_eval.pkl"
    if os.path.exists(p):
        Q = pd.concat([pd.read_pickle(p), Q]).drop_duplicates(["wallet", "token_id"], keep="last")
    Q.to_pickle(p)
    print(Q.groupby("wallet").clv.agg(["mean", "median", "count", lambda s: (s > 0).mean()]).round(3).to_string())
