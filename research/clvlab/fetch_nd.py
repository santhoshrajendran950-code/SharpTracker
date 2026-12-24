#!/usr/bin/env python3
"""Speed test data (PRIVATE, ~/nl-research/clvlab/nd/): for every wallet in the all-time top
tenth by CLV as of 2026-10-31, its Nov 1 to Dec 23 2026 trades (data-api v2 /activity), the
gamma event of each traded market (kickoff = market gameStartTime, else event startTime), and
5-minute price bars (v2 /prices-history) for each bet token from 3 h before the first fill to kickoff.
Read-only; waits while a production sweep holds its lock; ~6 calls/s. Resumable."""
import json, os, re, subprocess, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode
from datetime import datetime
import pandas as pd

OUT = os.path.expanduser("~/nl-research/clvlab/nd")
LOCK = "/tmp/.nightly-sweep.lock"
RATE = 6.0
START, END = 1793491200, 1797984000   # 2026-11-01, 2026-12-23 00:00 UTC
os.makedirs(OUT, exist_ok=True)
lk, nxt = threading.Lock(), [0.0]


def get(url, tries=5):
    for i in range(tries):
        while os.path.exists(LOCK):
            time.sleep(2)
        with lk:
            w = max(0, nxt[0] - time.time()); nxt[0] = max(nxt[0], time.time()) + 1 / RATE
        time.sleep(w)
        p = subprocess.run(["curl", "-s", "--compressed", "--max-time", "30", "-w", "\n%{http_code}", url],
                           capture_output=True, text=True)
        body, _, code = p.stdout.rpartition("\n")
        if code == "200":
            try:
                return json.loads(body)
            except ValueError:
                pass
        time.sleep(1.5 * (i + 1) ** 2)
    return None


def load(n):
    try:
        return json.load(open(f"{OUT}/{n}"))
    except (OSError, ValueError):
        return {}


def save(n, o):
    json.dump(o, open(f"{OUT}/{n}.tmp", "w")); os.replace(f"{OUT}/{n}.tmp", f"{OUT}/{n}")


def ts(s):
    if not s:
        return None
    s = s.strip().replace("Z", "+00:00").replace(" ", "T", 1)
    if s[-3] in "+-":
        s += ":00"
    try:
        return int(datetime.fromisoformat(s).timestamp())
    except ValueError:
        return None


def jl(v):
    return v if isinstance(v, list) else json.loads(v or "[]")


def activity(w):
    rows, cur = [], None
    for _ in range(50):
        q = {"user": w, "start": START, "end": END, "limit": 1000, "type": "TRADE"}
        if cur:
            q["cursor"] = cur
        js = get("https://data-api.polymarket.com/v2/activity?" + urlencode(q))
        if not isinstance(js, dict):
            return w, None
        rows += [r for r in js.get("data") or [] if (r.get("proxy_wallet") or "").lower() == w.lower()]
        cur = (js.get("pagination") or {}).get("next_cursor")
        if not cur:
            return w, rows
    return w, rows


def main():
    top = pd.read_pickle(os.path.expanduser("~/nl-research/clvlab/top_oct31.pkl"))
    act = load("activity.json")
    todo = [w for w in top.index if w not in act]
    print(len(todo), "wallets to read", flush=True)
    with ThreadPoolExecutor(4) as ex:
        for i, (w, rows) in enumerate(ex.map(activity, todo)):
            if rows is not None:
                act[w] = rows
            if i % 20 == 19:
                save("activity.json", act); print("wallets", i + 1, flush=True)
    save("activity.json", act)
    ev = load("events.json")
    # main game events only (slug ends in the game date), as in the backtest's slates
    slugs = sorted({r["event_slug"] for rows in act.values() for r in rows
                    if re.search(r"-20\d\d-\d\d-\d\d$", r.get("event_slug") or "")} - set(ev))
    print(len(slugs), "events to read", flush=True)

    def event(s):
        d = get(f"https://gamma-api.polymarket.com/events?slug={s}")
        if not d:
            return s, None
        e = d[0]
        return s, {"start": e.get("startTime"), "tags": [t.get("slug") for t in e.get("tags") or []],
                   "markets": {m.get("conditionId"): {"q": m.get("question"), "t": jl(m.get("clobTokenIds")),
                               "k": m.get("gameStartTime"), "closed": bool(m.get("closed")),
                               "p": jl(m.get("outcomePrices")), "smt": m.get("sportsMarketType")}
                               for m in e.get("markets") or []}}
    with ThreadPoolExecutor(4) as ex:
        for i, (s, e) in enumerate(ex.map(event, slugs)):
            if e is not None:
                ev[s] = e
            if i % 200 == 199:
                save("events.json", ev); print("events", i + 1, flush=True)
    save("events.json", ev)

    # bet tokens needing bars: pregame sports trades
    need = {}
    for rows in act.values():
        for r in rows:
            e = ev.get(r.get("event_slug"))
            m = (e or {}).get("markets", {}).get(r.get("condition_id"))
            if not m or len(m["t"]) != 2:
                continue
            k = ts(m["k"]) or None
            if not k or r["timestamp"] >= k:
                continue
            tok = str(r["token_id"]) if r["side"] == "BUY" else str(m["t"][1 - m["t"].index(str(r["token_id"]))]) \
                if str(r["token_id"]) in m["t"] else None
            if tok is None:
                continue
            a, b = need.get(tok, (r["timestamp"], k))
            need[tok] = (min(a, r["timestamp"]), k)
    px = load("prices.json")
    todo = sorted([(t, a, k) for t, (a, k) in need.items() if t not in px], key=lambda x: x[2])
    print(len(todo), "tokens to price (oldest first)", flush=True)

    def bars(x):
        t, a, k = x
        d = get(f"https://data-api.polymarket.com/v2/prices-history?token_id={t}&start={a - 3 * 3600}&end={k + 300}&bucket_seconds=300")
        return t, None if d is None else [[p["timestamp"], p["price"]] for p in d.get("data") or []]
    with ThreadPoolExecutor(4) as ex:
        for i, (t, d) in enumerate(ex.map(bars, todo)):
            if d is not None:
                px[t] = d
            if i % 500 == 499:
                save("prices.json", px); print("prices", i + 1, "of", len(todo), flush=True)
    save("prices.json", px)
    print("done; empty bars", sum(not v for v in px.values()), "of", len(px))


if __name__ == "__main__":
    main()
