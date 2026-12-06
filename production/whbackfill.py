#!/usr/bin/env python3
"""
Backfill wager history for traders the emails feature but the store barely knows.
Santhosh, 2026-11-05 ("build 3"): 100 of this season's 157 emailed NBA plays came
from traders with no 2025-26 NBA record, so "x typical" fell back to open positions
and no closing-line licence could be judged.

    python3 whbackfill.py --recent 14         # wallets on the last 14 days of email boards
    python3 whbackfill.py 0xabc... 0xdef...   # named wallets
    python3 whbackfill.py --report            # the NBA closing-line table

For each target wallet with fewer than MIN_N stored wagers:
  1. Pull DAYS of /activity BUY trades (3-day chunks: the offset caps at 5000).
  2. Sum USDC per asset = one wager per position, and add each to wallethist.json
     (vs_hist / hist_ok then work for that wallet). Marked `backfilled` so a wallet
     is never added twice.
  3. For its NBA positions, closing price = last trade before the game's start, and
     CLV = close - average entry. Written to nbaclv.json:
     {wallet: {user, n, clv, licensed}}, licensed = n >= 30 and mean CLV > 0.
     The licence is RECORDED, not used by any gate. EXP-041 decides that.

Reads wait on the sweep lock between wallets and never hold it, and every request
goes through check.get (paced). PRIVATE: both files are keyed on wallets.
"""
import json, os, sys, time
from collections import defaultdict
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import check as chk
import wallethist as W

DAYS, CHUNK, PAGE, OFFSET_CAP = 90, 3, 500, 5000
MIN_N = W.MIN_N if hasattr(W, "MIN_N") else 20
LICENCE_N = 30
CLV_FILE = os.path.join(HERE, "nbaclv.json")
# The 04:30 `wallethist.py --build` rebuilds the store from research windows only,
# which would wipe anything added here. So the pulled wagers live in their own file
# and `--apply` re-adds them right after every build (run-wallethist.sh).
CACHE = os.path.join(HERE, "whbackfill-wagers.json")
REFRESH_DAYS = 30


def wait_lock(max_s=900):
    """Pause while any sweep holds the lock, so a backfill never competes with an
    email or board sweep for the rate limit (2026-11-05: it cost a board 49 wallets)."""
    t0 = time.time()
    while os.path.exists(chk.SWEEP_LOCK) and time.time() - t0 < max_s:
        time.sleep(5)


def get(url):
    wait_lock()
    return chk.get(url)


def load_cache():
    try:
        return json.load(open(CACHE))
    except (OSError, ValueError):
        return {}


def apply(store, cache, wallets=None):
    """Add cached wagers to the store, once per build (the flag dies with a rebuild)."""
    n = 0
    for w, c in cache.items():
        if wallets is not None and w not in wallets:
            continue
        rec = store["wallets"].get(w) or {}
        if rec.get("backfilled"):
            continue
        for usd, ts in c["wagers"]:
            W.observe(store, w, usd, c.get("user"), ts)
        store["wallets"].setdefault(w, {"n": 0})["backfilled"] = c["built"]
        n += 1
    return n


def buys(w, days=DAYS):
    """{asset: {usd, shares, slug, ts}} from BUY trades; None if any chunk failed."""
    end = int(time.time())
    start = end - days * 86400
    pos = defaultdict(lambda: {"usd": 0.0, "shares": 0.0, "slug": None, "ts": None})
    a = start
    while a < end:
        b = min(a + CHUNK * 86400, end)
        for off in range(0, OFFSET_CAP + PAGE, PAGE):
            rows = get(f"https://data-api.polymarket.com/activity?user={w}&type=TRADE"
                           f"&start={a}&end={b}&limit={PAGE}&offset={off}")
            if rows is None:
                return None
            for r in rows:
                if r.get("side") != "BUY" or not r.get("asset"):
                    continue
                p = pos[r["asset"]]
                p["usd"] += float(r.get("usdcSize") or 0)
                p["shares"] += float(r.get("size") or 0)
                p["slug"] = r.get("eventSlug") or r.get("slug")
                p["ts"] = min(p["ts"] or r["timestamp"], r["timestamp"])
            if len(rows) < PAGE:
                break
        a = b
    return pos


_EV = {}


def close_of(slug, asset):
    if slug not in _EV:
        ev = get(f"https://gamma-api.polymarket.com/events?slug={slug}") or []
        _EV[slug] = ev[0] if ev else {}
    st = _EV[slug].get("startTime")
    if not st:
        return None
    t = int(datetime.fromisoformat(st.replace("Z", "+00:00")).timestamp())
    if t > time.time():
        return None
    js = get(f"https://clob.polymarket.com/prices-history?market={asset}"
                 f"&startTs={t - 3600}&endTs={t}&fidelity=1") or {}
    h = js.get("history") or []
    return h[-1]["p"] if h else None


def targets_recent(days):
    st = json.load(open(os.path.join(HERE, "windows-state.json")))["games"]
    cut = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    ws = set()
    for slug, g in st.items():
        if slug[-10:] >= cut:
            for k in (g.get("positions") or {}):
                ws.add(k.split("|", 1)[0])
    # plus everything the Sharp Alert emailed (wallet|slug|market|side -> sent at)
    try:
        al = json.load(open(os.path.join(HERE, chk.ALERT_SNAP))).get("alerted") or {}
        ws |= {k.split("|", 1)[0] for k, t in al.items() if t[:10] >= cut}
    except (OSError, ValueError):
        pass
    return {w for w in ws if w.startswith("0x")}


def main(argv):
    if "--report" in argv:
        d = json.load(open(CLV_FILE)) if os.path.exists(CLV_FILE) else {}
        print(f"{'trader':24} {'NBA bets':>8} {'CLV pts':>8}  licence")
        for w, v in sorted(d.items(), key=lambda kv: -(kv[1].get("n") or 0)):
            print(f"{(v.get('user') or w[:10])[:24]:24} {v['n']:>8} "
                  f"{(v['clv'] * 100 if v['clv'] is not None else float('nan')):>+8.2f}  "
                  f"{'yes' if v['licensed'] else 'no'}")
        return 0
    cache = load_cache()
    if "--apply" in argv:
        store = W.load()
        n = apply(store, cache)
        if n:
            W.save(store)
        print(f"[{time.strftime('%F %T')}] applied cached history for {n} wallets")
        return 0
    if "--recent" in argv:
        ws = targets_recent(int(argv[argv.index("--recent") + 1]))
    else:
        ws = {a for a in argv if a.startswith("0x")}
    budget = float(argv[argv.index("--max-minutes") + 1]) * 60 if "--max-minutes" in argv else None
    t0 = time.time()
    store = W.load()
    clv = json.load(open(CLV_FILE)) if os.path.exists(CLV_FILE) else {}
    stale = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
    old = (datetime.now() - timedelta(days=REFRESH_DAYS)).strftime("%Y-%m-%d")
    # wager history: thin wallets with no fresh cached pull. NBA closing-line
    # record: every target, refreshed weekly. One /activity pull serves both.
    hist = lambda w: (store["wallets"].get(w, {}).get("n", 0) < MIN_N
                      and (cache.get(w) or {}).get("built", "") < old)
    todo = [w for w in ws if hist(w) or (clv.get(w) or {}).get("built", "") < stale]
    todo.sort(key=lambda w: (not hist(w), (clv.get(w) or {}).get("built", "")))
    print(f"[{time.strftime('%F %T')}] {len(ws)} candidate wallets · {len(todo)} to read "
          f"({sum(map(hist, todo))} also need wager history)", flush=True)
    done = 0
    for i, w in enumerate(todo, 1):
        if budget and time.time() - t0 > budget:
            print(f"  time budget reached: {len(todo) - done} left for the next run")
            break
        pos = buys(w)
        if pos is None:
            print(f"  {w[:10]} FAILED, skipped (nothing written)", flush=True)
            continue
        user = (store["wallets"].get(w) or {}).get("user")
        n = 0
        if hist(w):
            wag = [[round(p["usd"], 2), p["ts"]] for p in pos.values() if p["usd"] >= 1]
            cache[w] = {"user": user, "built": time.strftime("%Y-%m-%d"), "wagers": wag}
            json.dump(cache, open(CACHE + ".tmp", "w"))
            os.replace(CACHE + ".tmp", CACHE)
            store = W.load()                     # re-read: a build may have run meanwhile
            apply(store, cache, {w})
            W.save(store)
            n = len(wag)
        diffs = []
        for asset, p in pos.items():
            if (p["slug"] or "").startswith("nba-") and p["shares"] > 0 and p["usd"] >= 100:
                c = close_of(p["slug"], asset)
                if c is not None:
                    diffs.append(c - p["usd"] / p["shares"])
        m = sum(diffs) / len(diffs) if diffs else None
        clv[w] = {"user": user, "n": len(diffs), "clv": m,
                  "licensed": len(diffs) >= LICENCE_N and (m or 0) > 0,
                  "built": time.strftime("%Y-%m-%d")}
        json.dump(clv, open(CLV_FILE + ".tmp", "w"))
        os.replace(CLV_FILE + ".tmp", CLV_FILE)
        done += 1
        print(f"  [{i}/{len(todo)}] {(user or w[:10])[:22]:22} {n:>5} wagers · NBA {len(diffs):>3}"
              + (f" · CLV {m * 100:+.2f} pts" if m is not None else ""), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
