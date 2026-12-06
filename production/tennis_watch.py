#!/usr/bin/env python3
"""
Tennis big-play watcher: pregame AND in-play, any wallet, every main tennis market.

    tennis_watch.py            print new big plays (and remember them)
    tennis_watch.py --dry      print what qualifies now, remember nothing

Added 2026-11-06 (Santhosh: "Alert me whenever a big tennis play like Ruud
comes in. Always email"). juice-fruit put $177K on Ruud ML vs Borges at Paris,
bought 5:08-5:26 PM, after the 5:10 start. alert.sh only looks at pregame games
(check.py's LEAD_MIN floor), so that play reached no inbox.

This walks market-first like holders.py: each live or upcoming main tennis
market's top holders, then each holder's SPORTS leaderboard record. That sees
wallets outside the 1,080 pool and costs ~1 call per market, not per wallet.

A play qualifies when ALL hold:
  position value >= $25K   (holders report shares x current price, not cost)
  hold >= 3% and sports P/L >= $250K
  size >= 2x the wallet's career median wager (wallethist) when that median is
  trusted; otherwise the position must be >= $50K on size alone

Prints nothing when nothing is new, so run-tennis.sh emails on any output.
A play already sent is sent again only if the position grows by 50%+.
"""
import json, os, re, sys, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import check as chk
import wallethist

MIN_USD = 25_000
MIN_HOLD = 3.0
MIN_PNL = 250_000
MIN_VS_MED = 2.0
NO_HIST_USD = 50_000
REGROW = 1.5
STATE = os.path.join(HERE, "tennis-watch.json")

GAMMA = ("https://gamma-api.polymarket.com/events?tag_slug=tennis&closed=false"
         "&limit=10&offset={off}&start_time_min={lo}&start_time_max={hi}")
HOLD = "https://data-api.polymarket.com/holders?market={cid}&limit=50"
LB = ("https://data-api.polymarket.com/v1/leaderboard?category=SPORTS"
      "&timePeriod=ALL&limit=1&user={w}")
MINOR = re.compile(r"^(M15|M25|W15|W35|W50|W75|W100|ITF|Challenger|UTR)\b", re.I)


def plist(x):
    if isinstance(x, str):
        try:
            return json.loads(x)
        except ValueError:
            return []
    return x or []


def slate(now):
    lo = (now - timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
    hi = (now + timedelta(hours=20)).strftime("%Y-%m-%dT%H:%M:%SZ")
    evs, off = [], 0
    while off < 500:
        got = chk.get(GAMMA.format(off=off, lo=lo, hi=hi))
        if got is None:
            sys.exit("tennis slate lookup failed")
        evs += got
        if len(got) < 10:
            break
        off += 10
    return [e for e in evs if not MINOR.match(e.get("title") or "")
            and "player-props" not in e.get("slug", "")]


def main_markets(ev):
    title = (ev.get("title") or "").strip()
    for m in ev.get("markets", []):
        q = (m.get("question") or "").strip()
        if m.get("closed"):
            continue
        if q == title or re.match(r"^Spread: .+\([+-][\d.]+\)$", q) \
                or re.match(rf"^{re.escape(title)}: O/U [\d.]+$", q):
            yield q, m


def holders(job):
    ev, q, m = job
    d = chk.get(HOLD.format(cid=m.get("conditionId")))
    if d is None:
        return None
    names, toks = plist(m.get("outcomes")), [str(t) for t in plist(m.get("clobTokenIds"))]
    prices = [float(p) for p in plist(m.get("outcomePrices"))] or [0.5] * len(names)
    out = []
    for blk in d:
        tok = str(blk.get("token"))
        if tok not in toks:
            continue
        i = toks.index(tok)
        for h in blk.get("holders", []):
            usd = float(h.get("amount") or 0) * prices[i]
            decided = prices[i] >= chk.DECIDED_PX or prices[i] <= 1 - chk.DECIDED_PX
            if usd >= MIN_USD and not decided:
                out.append({"wallet": h.get("proxyWallet"), "name": h.get("name") or h.get("pseudonym") or "",
                            "event": ev, "market": q, "cid": m.get("conditionId"),
                            "side": names[i], "price": prices[i], "usd": usd})
    return out


def record(w):
    r = chk.get(LB.format(w=w))
    if r is None:
        return None
    r = r[0] if r else {}
    vol, pnl = float(r.get("vol") or 0), float(r.get("pnl") or 0)
    return {"pnl": pnl, "vol": vol, "hold": pnl / vol * 100 if vol else 0.0}


def main():
    dry = "--dry" in sys.argv
    now = datetime.now(timezone.utc)
    evs = slate(now)
    jobs = [(e, q, m) for e in evs for q, m in main_markets(e)]
    with ThreadPoolExecutor(2) as ex:          # /holders throttles hard above 2
        res = list(ex.map(holders, jobs))
    failed = sum(r is None for r in res)
    rows = [h for r in res if r for h in r]
    recs = {}
    with ThreadPoolExecutor(2) as ex:
        for w, r in zip({h["wallet"] for h in rows},
                        ex.map(record, {h["wallet"] for h in rows})):
            recs[w] = r
    if jobs and failed > len(jobs) / 2:
        sys.exit(f"{failed}/{len(jobs)} tennis holder lookups failed")

    store = wallethist._store()
    picks = []
    for h in rows:
        r = recs.get(h["wallet"])
        if not r or r["hold"] < MIN_HOLD or r["pnl"] < MIN_PNL:
            continue
        vs, med, n, trusted = wallethist.rel(h["wallet"], h["usd"], store)
        if trusted:
            if vs < MIN_VS_MED:
                continue
            size = f"{vs:.1f}x career median (${med:,.0f}, n={n})"
        else:
            if h["usd"] < NO_HIST_USD:
                continue
            size = "no trusted wager history"
        h.update(r, size=size)
        picks.append(h)

    try:
        state = json.load(open(STATE))
    except (FileNotFoundError, ValueError):
        state = {}
    fresh = []
    for h in sorted(picks, key=lambda h: -h["usd"]):
        k = f"{h['wallet']}|{h['cid']}|{h['side']}"
        if k not in state or h["usd"] >= state[k] * REGROW:
            h["upsize"] = k in state
            fresh.append(h)
            state[k] = h["usd"]
    if not dry:
        json.dump(state, open(STATE, "w"))
    if not fresh:
        return 0

    print(f"{len(fresh)} big tennis play(s) · {now.astimezone():%a %-I:%M %p %Z}")
    for h in fresh:
        ev = h["event"]
        st = datetime.fromisoformat(ev["startTime"].replace("Z", "+00:00"))
        mins = (st - now).total_seconds() / 60
        when = "LIVE" if mins < 0 else f"in {int(mins // 60)}h{int(mins % 60):02d}m"
        side = h["side"] if h["market"] == ev.get("title") else f"{h['market']} — {h['side']}"
        print(f"\n{'UPSIZED' if h['upsize'] else 'NEW'}  ${h['usd']:,.0f} on {side}  {chk.am(h['price'])}")
        print(f"     {ev.get('title')} · {st.astimezone():%-I:%M %p} ({when})")
        print(f"     {h['name'] or h['wallet'][:10]} · {h['hold']:.1f}% hold · "
              f"{chk.m0(h['pnl'])} sports P/L · {h['size']}")
    print("\nValue is shares x current price, not what they paid. Informational only, not advice.")
    if failed:
        print(f"({failed}/{len(jobs)} markets could not be read this pass)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
