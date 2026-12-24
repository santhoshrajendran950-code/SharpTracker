#!/usr/bin/env python3
"""Speed test at 1 minute: 1-minute bars are kept about 7 days, so only plays from the last
week (first fill on or after Dec 16 2026) can be graded at +1, +2, +5 and +10 minutes.
Reads speed_plays.pkl from speed.py; fetches 1-minute bars (PRIVATE, nd/prices_1m.json)."""
import json, os
import numpy as np, pandas as pd
import fetch_nd as FN
from concurrent.futures import ThreadPoolExecutor

D = FN.OUT
P = pd.read_pickle(f"{D}/speed_plays.pkl")
P = P[P.t0 >= 1797379200]                      # 2026-12-16 00:00 UTC
px = FN.load("prices_1m.json")
todo = [(t, a, k) for t, a, k in zip(P.token, P.t0, P.kick) if t not in px]
def one(x):
    t, a, k = x
    d = FN.get(f"https://data-api.polymarket.com/v2/prices-history?token_id={t}&start={a - 600}&end={k}&bucket_seconds=60")
    return t, None if d is None else [[p["timestamp"], p["price"]] for p in d.get("data") or []]
with ThreadPoolExecutor(4) as ex:
    for t, d in ex.map(one, todo):
        if d is not None:
            px[t] = d
FN.save("prices_1m.json", px)
fee = {"polymarket": lambda p, c: 0.0075 * 4 * p * (1 - p), "novig": lambda p, c: 0.03 * (1 - p),
       "prophetx": lambda p, c: 0.02 * c * (1 - p) / p}
rows = []
for r in P.itertuples():
    bars = [(int(a), float(b)) for a, b in px.get(r.token) or [] if 0 < float(b) < 1 and int(a) + 60 <= r.kick]
    if not bars:
        continue
    x = {"slug": r.slug, "close": r.close, "p0": r.p0}
    for d in (1, 2, 5, 10):
        x[d] = next((b for a, b in bars if a >= r.t0 + d * 60), np.nan)
    rows.append(x)
X = pd.DataFrame(rows)
print(len(P), "plays since Dec 16;", len(X), "with 1-minute bars; trader CLV", round((X.close / X.p0 - 1).mean(), 4))
for d in (1, 2, 5, 10):
    y = X[X[d].notna()]
    s = f"+{d:2d} min: plays {len(y):4d} before fee {(y.close / y[d] - 1).mean():+.4f}"
    for v, fn in fee.items():
        s += f"  {v} {(y.close / y[d] - 1 - fn(y[d], y.close)).mean():+.4f}"
    print(s)
