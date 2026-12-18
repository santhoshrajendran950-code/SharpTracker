#!/usr/bin/env python3
"""Send lab step 1: results and 5-minute price paths for every play the live
system ever logged (signals.jsonl) or emailed (alert.log).

    python3 research/sendlab/fetch.py            # resumable, read-only on ~/.nightly-line

The CLOB price-history endpoint the pipeline used is retired (it answers with an
error since about 2026-12-10), so this reads data-api v2 /prices-history. Never
sends a data-api request while a production sweep holds the lock, and stays well
under the measured ~17/s bucket. Output (PRIVATE, not in the repo):
~/nl-research/sendlab/{events,prices}.json
"""
import json, os, re, subprocess, threading, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

LIVE = os.path.expanduser("~/.nightly-line")
OUT = os.path.expanduser("~/nl-research/sendlab")
LOCK = None
RATE = 6.0         # data-api calls/s: a third of the measured refill, so the bucket stays full for production


def get(url, tries=5):
    for i in range(tries):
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


def ts(s):
    s = s.strip().replace("Z", "+00:00").replace(" ", "T", 1)
    if s[-3] in "+-":
        s += ":00"
    return int(datetime.fromisoformat(s).timestamp())


def jl(v):
    return v if isinstance(v, list) else json.loads(v or "[]")


def save(name, obj):
    p = os.path.join(OUT, name)
    json.dump(obj, open(p + ".tmp", "w"))
    os.replace(p + ".tmp", p)


def load(name):
    try:
        return json.load(open(os.path.join(OUT, name)))
    except (OSError, ValueError):
        return {}


def main():
    global LOCK
    src = open(os.path.join(LIVE, "check.py")).read()
    LOCK = re.search(r'^SWEEP_LOCK\s*=\s*"([^"]+)"', src, re.M).group(1)
    sig = [json.loads(l) for l in open(os.path.join(LIVE, "signals.jsonl"))]
    ev = load("events.json")
    slugs = [s for s in sorted({r["slug"] for r in sig}) if not (ev.get(s) or {}).get("closed")]
    print(len(slugs), "events to read", flush=True)

    def one(s):
        d = get(f"https://gamma-api.polymarket.com/events?slug={s}")
        if not d:
            return s, None
        e = d[0]
        return s, {"closed": bool(e.get("closed")), "start": e.get("startTime"), "markets": [
            {"q": (m.get("question") or "").strip(), "o": jl(m.get("outcomes")),
             "p": [float(x) for x in jl(m.get("outcomePrices"))], "t": jl(m.get("clobTokenIds")),
             "k": m.get("gameStartTime"), "closed": bool(m.get("closed"))} for m in e.get("markets") or []]}
    with ThreadPoolExecutor(4) as ex:
        for i, (s, e) in enumerate(ex.map(one, slugs)):
            if e:
                ev[s] = e
            if i % 200 == 199:
                save("events.json", ev); print("events", i + 1, flush=True)
    save("events.json", ev)
    print("events have", sum(r["slug"] in ev for r in sig), "of", len(sig), "rows", flush=True)

    # every play the sweep saw in any pool wallet's book (shadow-seen.json), not only what qualified, from the
    # start of the holdout (2026-11-04): the live, point-in-time test of wider rules
    first = {}
    for r in sig:
        k = (r["slug"], r["market"], r["side"])
        first[k] = min(first.get(k, 1 << 40), ts(r["logged"]))
    extra = {}
    for k, v in json.load(open(os.path.join(LIVE, "shadow-seen.json"))).items():
        _, slug, mkt, side = k.split("|", 3)
        if v[:10] >= "2026-11-04" and (slug, mkt, side) not in first:
            extra[(slug, mkt, side)] = min(extra.get((slug, mkt, side), 1 << 40), ts(v))
    need = sorted({k[0] for k in extra} - set(ev))
    print(len(need), "more events", flush=True)
    with ThreadPoolExecutor(4) as ex:
        for s, e in ex.map(one, need):
            if e:
                ev[s] = e
    # soccer totals, spreads and props live in a sibling "<slug>-more-markets" event
    have = {(s, m["q"]) for s, e in ev.items() for m in e["markets"]}
    more = sorted({s for s, q, _ in [*first, *extra] if (s, q.strip()) not in have and s + "-more-markets" not in ev})
    print(len(more), "sibling events to try", flush=True)
    with ThreadPoolExecutor(6) as ex:
        for s, e in ex.map(one, [m + "-more-markets" for m in more]):
            ev[s] = e or {"closed": True, "start": None, "markets": []}
    save("events.json", ev)
    px, miss = {k: v for k, v in load("prices.json").items() if v}, 0
    queued = set()
    todo = []
    for plays in (sorted(first.items(), key=lambda x: -x[1]), sorted(extra.items(), key=lambda x: -x[1])):
        for (slug, mkt, side), t0 in plays:
            for m in [m for x in (slug, slug + "-more-markets") for m in (ev.get(x) or {}).get("markets", [])]:
                if m["q"] == mkt.strip() and side in m["o"] and len(m["t"]) == len(m["o"]) == 2:
                    k = m["k"] or ev[slug]["start"]
                    if k and (tok := m["t"][0]) not in px and tok not in queued:
                        queued.add(tok)                  # two outcomes: the other side is 1 - p
                        todo.append((tok, min(t0, ts(k)) - 900, ts(k) + 600))
                    break
            else:
                miss += 1
    print(len(todo), "tokens to price;", miss, "plays with no matching market", flush=True)
    lk, nxt = threading.Lock(), [time.time()]

    def price(x):
        tok, a, b = x
        while os.path.exists(LOCK):
            time.sleep(1)
        with lk:
            w = max(0, nxt[0] - time.time()); nxt[0] = max(nxt[0], time.time()) + 1 / RATE
        time.sleep(w)
        a = max(a, b - 10 * 86400)
        # 5-minute bars are kept about 60 days, 30-minute about 90
        bar = 300 if time.time() - b < 58 * 86400 else 1800 if time.time() - b < 88 * 86400 else 3600
        return tok, get(f"https://data-api.polymarket.com/v2/prices-history?token_id={tok}&start={a}&end={b}&bucket_seconds={bar}")
    with ThreadPoolExecutor(6) as ex:
        for i, (tok, d) in enumerate(ex.map(price, todo)):
            if d is not None:
                px[tok] = [[x["timestamp"], x["price"]] for x in d.get("data") or []]
            if i % 500 == 499:
                save("prices.json", px); print("prices", i + 1, "of", len(todo), flush=True)
    save("prices.json", px)
    print("done; empty", sum(not v for v in px.values()), "of", len(px))


if __name__ == "__main__":
    main()
