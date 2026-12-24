#!/usr/bin/env python3
"""Step 7 add-on: for the candidate wallets, share of test bets whose first entry came
after kickoff (live) vs before (pregame). Kickoff from gamma events (startTime).
Reads candidates.pkl, bets.pkl. Writes candidates_live.pkl"""
import json, os
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode
import numpy as np, pandas as pd
import pv

if __name__ == "__main__":
    C = pd.read_pickle(os.path.join(pv.OUT, "candidates.pkl"))
    B = pd.read_pickle(os.path.join(pv.OUT, "bets.pkl"))
    T = B[B.keep & B.wallet.isin(C.index) & (B.gdate >= "2026-01-01")].copy()
    ev = sorted(T.event.unique())
    cache_p = os.path.join(pv.OUT, "kickoffs.json")
    kick = json.load(open(cache_p)) if os.path.exists(cache_p) else {}
    todo = [e for e in ev if e not in kick]

    def look(chunk):
        d = pv.get("https://gamma-api.polymarket.com/events?" + urlencode([("slug", s) for s in chunk]))
        return {e["slug"]: e.get("startTime") or e.get("endDate") for e in (d or [])}

    chunks = [todo[i:i + 20] for i in range(0, len(todo), 20)]
    with ThreadPoolExecutor(4) as ex:
        for got in ex.map(look, chunks):
            kick.update(got)
    json.dump(kick, open(cache_p, "w"))
    k = pd.to_datetime(T.event.map(kick), utc=True, errors="coerce")
    T["kick"] = (k - pd.Timestamp(0, tz="UTC")) / pd.Timedelta(seconds=1)
    T["live"] = np.where(T.kick.notna() & (T.first_entry_at > 0), T.first_entry_at >= T.kick, np.nan)
    s = T.groupby("wallet").live.agg(["mean", "count"])
    C["live_share"], C["live_known"] = s["mean"].reindex(C.index), s["count"].reindex(C.index)
    C.to_pickle(os.path.join(pv.OUT, "candidates_live.pkl"))
    print(f"{len(ev)} events, kickoff found for {sum(e in kick for e in ev)}; {pv.STATS}")
    print(C.assign(wallet=[pv.mask(w) for w in C.index]).set_index("wallet").round(3).to_string())
