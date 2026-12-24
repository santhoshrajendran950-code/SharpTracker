#!/usr/bin/env python3
"""How do Novig and ProphetX prices compare with Polymarket's at the same moment?
Hourly odds archive (~/.nightly-line/lines/, Odds API polls, Sep 20 to Dec 24 2026; NFL, NCAAF, MLB).
Price paid = implied probability of the quoted American odds, before each venue's fee.
Compares the same game, market, side and line at the same poll."""
import glob, json, os
import numpy as np, pandas as pd

rows = []
for f in sorted(glob.glob(os.path.expanduser("~/.nightly-line/lines/*.jsonl"))):
    for l in open(f):
        r = json.loads(l)
        if r.get("book") in ("PM", "NOVIG", "PX") and r.get("price") and r["t"] < r["start"]:
            rows.append((r["t"], r["sport"], r["mkt"], r["gid"], r["name"], r.get("point"), r["book"], r["price"]))
D = pd.DataFrame(rows, columns="t sport mkt gid name point book price".split())
D["prob"] = np.where(D.price > 0, 100 / (D.price + 100), -D.price / (-D.price + 100))
D["point"] = D.point.fillna(0)
W = D.pivot_table(index=["t", "sport", "mkt", "gid", "name", "point"], columns="book", values="prob", aggfunc="first")
fee = {"PM": lambda p: 0.0075 * 4 * p * (1 - p) * p,      # per $1 payout contract, so comparable as price + fee
       "NOVIG": lambda p: 0.03 * p * (1 - p),
       "PX": lambda p: 0.02 * p * (1 - p)}                # 2% of net winnings, expected at fair odds
for b in ("NOVIG", "PX"):
    x = W[["PM", b]].dropna()
    x = x[x.PM.between(0.2, 0.8)]
    d = (x[b] - x.PM) * 100
    dn = ((x[b] + fee[b](x[b])) - (x.PM + fee["PM"](x.PM))) * 100
    print(f"{b} vs PM: {len(x)} matched quotes  price diff (cents, + = dearer) mean {d.mean():+.2f} median {d.median():+.2f}"
          f"  share cheaper {(d < 0).mean():.0%}  same {(d == 0).mean():.0%}  | incl. fees mean {dn.mean():+.2f}")
    print(x.assign(d=d).reset_index().groupby(["sport", "mkt"]).d.agg(["size", "mean", "median"]).round(2).to_string())
