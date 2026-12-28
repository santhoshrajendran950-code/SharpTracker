#!/usr/bin/env python3
"""Who else bought the same side of getsonbase's markets in the same pre-kickoff window?
Pulls every trade on each of the markets getsonbase traded (data-api /v2/trades?condition=),
all pages (filters resent with the cursor). Output (PRIVATE): ~/nl-research/getsonbase/mkt_trades.jsonl"""
import json, os, sys
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "provable"))
import pv

D = os.path.expanduser("~/nl-research/getsonbase")


def pull(cid):
    q = {"condition": cid, "limit": 1000}; rows, cur, pages = [], None, 0
    while True:
        d = pv.get("https://data-api.polymarket.com/v2/trades?" + urlencode(dict(q, cursor=cur) if cur else q))
        if d is None:
            return cid, rows, "failed"
        rows += [{k: r.get(k) for k in ("proxy_wallet", "side", "token_id", "size", "price", "timestamp", "event_slug")} for r in d["data"]]
        pages += 1
        cur = (d.get("pagination") or {}).get("next_cursor")
        if not cur or not d["data"]:
            return cid, rows, "ok"
        if pages >= 300:
            return cid, rows, "capped"


if __name__ == "__main__":
    A = json.load(open(os.path.join(D, "trades.json")))["activity"]
    cids = sorted({a["condition_id"] for a in A if a["type"] == "TRADE"})
    with open(os.path.join(D, "mkt_trades.jsonl"), "w") as f, ThreadPoolExecutor(4) as ex:
        for cid, rows, st in ex.map(pull, cids):
            f.write(json.dumps({"cid": cid, "status": st, "rows": rows}) + "\n")
            print(cid[:10], st, len(rows), flush=True)
    print(pv.STATS)
