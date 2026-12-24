#!/usr/bin/env python3
"""Step 1b: 2,000 random frame markets -> all $10+ fills (both legs) -> wallet pool
(3+ such fills) -> up to 8,000 random wallets. Resumable.
Output: ~/nl-research/provable/{sample_markets.json, fills.jsonl, pool.json, wallets.json}"""
import json, os, random, sys
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode
import pv

N_MKT, N_WAL, SEED = 2000, 8000, 44
TR = "https://data-api.polymarket.com/v2/trades?"


def fills(cid):
    q = {"condition": cid, "taker_only": "false", "filter_type": "CASH", "filter_amount": 10, "limit": 1000}
    out, cur, pages = [], None, 0
    while True:
        d = pv.get(TR + urlencode(dict(q, cursor=cur) if cur else q))  # cursor alone silently ends the walk
        if d is None:
            return cid, out, "failed"
        out += [(r["proxy_wallet"], r["side"], r["size"], r["price"], r["timestamp"], r["token_id"]) for r in d["data"]]
        pages += 1
        cur = (d.get("pagination") or {}).get("next_cursor")
        if not cur or not d["data"]:
            return cid, out, "ok"
        if pages >= 200:
            return cid, out, "capped"


def main():
    F = [json.loads(l) for l in open(os.path.join(pv.OUT, "frame.jsonl"))]
    F = list({m["cid"]: m for m in F}.values())
    F.sort(key=lambda m: m["cid"])
    S = random.Random(SEED).sample(F, N_MKT)
    json.dump(S, open(os.path.join(pv.OUT, "sample_markets.json"), "w"))
    fp = os.path.join(pv.OUT, "fills.jsonl")
    done = set()
    if os.path.exists(fp):
        done = {json.loads(l)["cid"] for l in open(fp)}
    todo = [m["cid"] for m in S if m["cid"] not in done]
    print(f"frame {len(F)} markets; sample {len(S)}; {len(todo)} to fetch", flush=True)
    with open(fp, "a") as f, ThreadPoolExecutor(4) as ex:
        for i, (cid, rows, st) in enumerate(ex.map(fills, todo), 1):
            f.write(json.dumps({"cid": cid, "status": st, "rows": rows}) + "\n")
            if i % 100 == 0:
                print(f"  {i}/{len(todo)} {pv.STATS}", flush=True)
    cnt, status = {}, {}
    for l in open(fp):
        d = json.loads(l)
        status[d["status"]] = status.get(d["status"], 0) + 1
        for w, side, size, price, ts, tok in d["rows"]:
            if size * price >= 10:
                cnt[w] = cnt.get(w, 0) + 1
    pool = sorted(w for w, c in cnt.items() if c >= 3)
    samp = sorted(random.Random(SEED).sample(pool, min(N_WAL, len(pool))))
    json.dump({"markets": status, "wallets_any_fill": len(cnt), "pool": len(pool), "sampled": len(samp)},
              open(os.path.join(pv.OUT, "pool.json"), "w"), indent=1)
    json.dump(samp, open(os.path.join(pv.OUT, "wallets.json"), "w"))
    print("market status", status, "| wallets with a $10+ fill", len(cnt), "| pool (3+)", len(pool),
          "| sampled", len(samp), pv.STATS)


if __name__ == "__main__":
    main()
