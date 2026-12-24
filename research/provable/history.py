#!/usr/bin/env python3
"""Step 2: every position of each sampled wallet (/v2/positions CLOSED, and OPEN with
archived, which holds the unredeemed losers), all pages. Keeps sports game rows only.
Resumable. Output (PRIVATE): ~/nl-research/provable/hist/<wallet>.json"""
import json, os, sys, time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode
import pv

POS = "https://data-api.polymarket.com/v2/positions?"
MAX_PAGES = 400            # 400k rows per status: a cap we report, not a silent cut
HD = os.path.join(pv.OUT, "hist")
KEEP = ["condition_id", "token_id", "event_slug", "outcome_index", "avg_price", "total_size", "total_pnl",
        "realized_pnl", "entry_fees_usdc", "total_cost_usdc", "current_price", "status", "first_entry_at",
        "last_event_at", "title"]


def pull(w, status):
    q = {"user": w, "status": status, "limit": 1000}
    if status == "OPEN":
        q["include_archived"] = "true"
    rows, cur, pages, n = [], None, 0, 0
    while True:
        d = pv.get(POS + urlencode(dict(q, cursor=cur) if cur else q))  # cursor needs the anchor params too
        if d is None:
            return rows, n, "failed"
        pages += 1
        for r in d["data"]:
            n += 1
            if pv.game_league(r.get("event_slug")):
                rows.append([r.get(k) for k in KEEP])
        cur = (d.get("pagination") or {}).get("next_cursor")
        if not cur or not d["data"]:
            return rows, n, "ok"
        if pages >= MAX_PAGES:
            return rows, n, "capped"


def one(w):
    p = os.path.join(HD, w + ".json")
    if os.path.exists(p):
        return w, None
    out = {"wallet": w, "cols": KEEP}
    t0 = time.time()
    for st in ("CLOSED", "OPEN"):
        rows, n, s = pull(w, st)
        out[st] = {"rows": rows, "n_all": n, "status": s}
    out["secs"] = round(time.time() - t0, 1)
    json.dump(out, open(p + ".tmp", "w"))
    os.replace(p + ".tmp", p)
    return w, out


def main():
    os.makedirs(HD, exist_ok=True)
    W = json.load(open(os.path.join(pv.OUT, "wallets.json")))
    if len(sys.argv) > 1:
        W = W[:int(sys.argv[1])]
    if os.environ.get("PV_REVERSE"):        # a second worker walks the list from the other end
        W = W[::-1]
    t0, i = time.time(), 0
    with ThreadPoolExecutor(int(os.environ.get("PV_CONC", 5))) as ex:
        for w, o in ex.map(one, W):
            i += 1
            if i % 100 == 0:
                el = time.time() - t0
                print(f"  {i}/{len(W)} {el/60:.1f} min, eta {(len(W)-i)*el/i/60:.0f} min {pv.STATS}", flush=True)
    print("done", pv.STATS)


if __name__ == "__main__":
    main()
