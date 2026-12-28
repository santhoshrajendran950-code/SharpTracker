#!/usr/bin/env python3
"""Closing-line value for style-matched wallets: for up to 80 of each wallet's most recent
2026 soccer pregame bets, close = token price at kickoff (prices-history as_of), CLV = close/avg_price - 1.
avg_price can include in-play adds; closes outside 0.03-0.97 (bad kickoff times) are dropped.
Reads style_pool.pkl, bets2026_style.pkl. Writes clv_pool.pkl (PRIVATE)."""
import json, os, sys
from concurrent.futures import ThreadPoolExecutor
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(__file__))
import clvlib

O = os.path.expanduser("~/nl-research/provable")
if __name__ == "__main__":
    W = json.load(open(sys.argv[1])) if len(sys.argv) > 1 else None
    B = pd.read_pickle(O + "/bets2026_style.pkl")
    Q = B[B.wallet.isin(W) & B.soccer & B.pre]
    Q = Q.sort_values("kick").groupby("wallet").tail(80).copy()
    print(len(Q), "bets to price", flush=True)
    with ThreadPoolExecutor(6) as ex:
        Q["close"] = list(ex.map(lambda a: clvlib.price_at(*a), zip(Q.token, Q.kick)))
    c = pd.to_numeric(Q.close, errors="coerce")
    Q["clv"] = (c / Q.p - 1).where(c.between(0.03, 0.97))
    out = O + "/clv_pool.pkl"
    if os.path.exists(out):
        Q = pd.concat([pd.read_pickle(out), Q]).drop_duplicates(["wallet", "token"], keep="last")
    Q.to_pickle(out)
    print(Q.groupby("wallet").clv.agg(["mean", "median", "count"]).round(3).to_string())
