#!/usr/bin/env python3
"""Exploratory add-on: gamma kickoff (event startTime) for every event with a kept bet,
so each bet can be called pregame (first entry before kickoff) or live. Cache: kickoffs.json"""
import json, os
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode
import pandas as pd
import pv

if __name__ == "__main__":
    B = pd.read_pickle(os.path.join(pv.OUT, "bets.pkl"))
    ev = sorted(B[B.keep & ~B.mm].event.unique())
    p = os.path.join(pv.OUT, "kickoffs.json")
    kick = json.load(open(p)) if os.path.exists(p) else {}
    for l in open(os.path.join(pv.OUT, "frame.jsonl")):
        m = json.loads(l)
        kick.setdefault(m["event"], m["kick"])
    todo = [e for e in ev if e not in kick]
    print(len(ev), "events,", len(todo), "to look up", flush=True)

    def look(chunk):
        d = pv.get("https://gamma-api.polymarket.com/events?" + urlencode([("slug", s) for s in chunk]))
        return {e["slug"]: e.get("startTime") or e.get("endDate") for e in (d or [])}

    chunks = [todo[i:i + 20] for i in range(0, len(todo), 20)]
    with ThreadPoolExecutor(4) as ex:
        for i, got in enumerate(ex.map(look, chunks), 1):
            kick.update(got)
            if i % 500 == 0:
                print(f"  {i}/{len(chunks)} {pv.STATS}", flush=True)
                json.dump(kick, open(p, "w"))
    json.dump(kick, open(p, "w"))
    print("found", sum(e in kick for e in ev), "of", len(ev), pv.STATS)
