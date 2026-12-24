#!/usr/bin/env python3
"""CLV lab step 1: every >= $2,500 fill (maker and taker legs) the research windows
already hold, as one pickle. Output (PRIVATE): ~/nl-research/clvlab/tape.pkl
One row per (wallet, fill). Each fill is turned into a bet on one outcome token:
BUY token at p, or SELL token at p == buy the other outcome at 1-p (binary markets)."""
import glob, json, os
from multiprocessing import Pool
import pandas as pd

ROOT = os.path.expanduser("~/nl-research/windows")
OUT = os.path.expanduser("~/nl-research/clvlab")
KEEP = ["proxyWallet", "side", "asset", "conditionId", "size", "price", "timestamp", "outcome",
        "outcomeIndex", "transactionHash", "_cid", "_slug", "_q", "_league", "_start"]


def one(f):
    rows = []
    for l in open(f):
        try:
            r = json.loads(l)
        except ValueError:
            continue
        if not r.get("proxyWallet"):
            continue
        rows.append({k: r.get(k) for k in KEEP})
    d = pd.DataFrame(rows)
    d["window"] = os.path.relpath(os.path.dirname(f), ROOT)
    return d


if __name__ == "__main__":
    fs = [f for f in glob.glob(f"{ROOT}/**/trades.jsonl", recursive=True) if "/_" not in f]
    with Pool(4) as p:
        D = pd.concat(p.map(one, fs), ignore_index=True)
    n = len(D)
    D = D.drop_duplicates(["proxyWallet", "transactionHash", "asset", "side", "size", "price"])
    D["kick"] = (pd.to_datetime(D["_start"], utc=True, format="ISO8601") - pd.Timestamp(0, tz="UTC")) // pd.Timedelta(seconds=1)
    D["timestamp"] = D["timestamp"].astype("int64")
    D = D.rename(columns={"proxyWallet": "wallet", "_cid": "cid", "_slug": "slug", "_q": "q", "_league": "league"})
    D.to_pickle(f"{OUT}/tape.pkl")
    print(len(fs), "files", n, "rows", len(D), "unique", D.wallet.nunique(), "wallets", D.cid.nunique(), "markets",
          D.slug.nunique(), "games")
    print(D.groupby("window").size().sort_index().to_string())
