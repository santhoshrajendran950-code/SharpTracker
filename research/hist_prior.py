#!/usr/bin/env python3
"""
Stage 3 — each wallet's record BEFORE the window, from its own activity.

    python3 hist_prior.py 2025-10 [--days 90] [--min-usd 10000]

The live system gates wallets on the leaderboard's lifetime hold and P/L. The
leaderboard cannot be read as of a past date, and reading it today would
select wallets on what they did AFTER the window — the survivorship trap the
production backtest documents. So the prior is rebuilt from /activity over the
PRIOR_DAYS before the window start:

    pnl   = Σ REDEEM usdc  −  Σ TRADE BUY usdc  +  Σ TRADE SELL usdc  (+ MERGE − SPLIT)
    vol   = Σ TRADE usdc
    hold  = pnl / vol

That is realised P/L on positions that settled inside the prior period, not the
leaderboard's mark-to-market figure; it is the closest honest analogue. Only
wallets that traded >= MIN_USD in the window are looked up (wallets.json), and
activity is read from Data API v2, 1,000 rows a page by cursor.

Writes windows/<ym>/prior.json: wallet -> {pnl, vol, hold, n_trades, days_active,
m30: {pnl, vol, hold}}. `m30` is the same sums over only the LAST 30 days before
the window start: the live thin/cold gate (check.annotate_record) reads month
P/L and volume, so lib/live_rules.py needs it to apply that gate.

    python3 hist_prior.py 2025-10 --backfill-m30 [--gate-only]

adds `m30` to a prior.json written before it existed, fetching only those 30
days (one call per 1,000 rows). --gate-only limits it to wallets whose 90-day
prior already clears the live hold and P/L bars, the only ones it can change.
Resumable; concurrency 2.
"""
import json, os, sys, time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lib"))
import btlib as B

ACT = "https://data-api.polymarket.com/v2/activity"     # v1 /activity answers 410 since 2026-11-02
PAGE, MAX_PAGES = 1000, 200
M30_DAYS = 30


def activity(w, a, b):
    """All of one wallet's rows in [a, b), v1 field names. Returns (rows, failed)."""
    rows, cur = [], None
    for _ in range(MAX_PAGES):
        q = {"user": w, "start": a, "end": b - 1, "limit": PAGE, "type": "TRADE,REDEEM,MERGE,SPLIT"}
        if cur:
            q["cursor"] = cur                # the other params must be repeated with it
        js = None
        for k in range(3):
            js = B.get(ACT + "?" + urlencode(q))
            if js is not None:
                break
            time.sleep(3 * (k + 1))
        d = js.get("data") if isinstance(js, dict) else None
        if not isinstance(d, list):
            return rows, True
        for r in d:
            # v2 can return every wallet of the same account: keep only this one
            if (r.get("proxy_wallet") or "").lower() == w.lower():
                rows.append({"type": r.get("type"), "side": r.get("side"), "timestamp": r.get("timestamp"),
                             "conditionId": r.get("condition_id"), "asset": r.get("token_id"),
                             "usdcSize": r.get("usdc_size")})
        cur = (js.get("pagination") or {}).get("next_cursor")
        if not cur:
            return rows, False
    return rows, True                        # page cap: never written as a full record


def summarise(rows):
    pnl = vol = 0.0
    n = 0
    days, traded, settled, won = set(), set(), set(), set()
    for r in rows:
        t = (r.get("type") or "").upper()
        usd = float(r.get("usdcSize") or 0)
        side = (r.get("side") or "").upper()
        cid = r.get("conditionId") or r.get("asset")
        if t == "TRADE":
            n += 1
            vol += usd
            pnl += usd if side == "SELL" else -usd
            if r.get("timestamp"):
                days.add(int(r["timestamp"]) // 86400)
            if cid:
                traded.add(cid)
        elif t == "REDEEM":
            pnl += usd
            if cid:
                settled.add(cid)          # a REDEEM row exists for losers too (usdc 0)
                if usd > 0:
                    won.add(cid)
        elif t == "MERGE":
            pnl += usd
        elif t == "SPLIT":
            pnl -= usd
    return {"pnl": pnl, "vol": vol, "hold": (pnl / vol * 100) if vol else 0.0,
            "n_trades": n, "days_active": len(days), "n_markets": len(traded),
            "n_settled": len(settled), "n_won": len(won)}


def last30(rows, b_ts):
    s = summarise([r for r in rows if int(r.get("timestamp") or 0) >= b_ts - M30_DAYS * 86400])
    return {"pnl": s["pnl"], "vol": s["vol"], "hold": s["hold"]}


def backfill_m30(d, prior, ppath, a_ts, b_ts, gate_only):
    todo = [w for w, x in prior.items() if "m30" not in x and not x.get("partial")
            and (not gate_only or (x["hold"] >= 1.5 and x["pnl"] >= 250_000))]
    print(f"backfill m30: {len(todo)} wallets", flush=True)
    m_ts = b_ts - M30_DAYS * 86400

    def one(w):
        rows, failed = activity(w, m_ts, b_ts)
        return w, last30(rows, b_ts), failed
    n = 0
    for w, m, failed in B.pmap(one, todo, concurrency=2, label="wallets", every=25):
        if failed:
            prior[w]["m30_partial"] = True     # counted, never written as a real month
        else:
            prior[w]["m30"] = m
        n += 1
        if n % 50 == 0:
            tmp = ppath + ".tmp"
            json.dump(prior, open(tmp, "w"))
            os.replace(tmp, ppath)
    tmp = ppath + ".tmp"
    json.dump(prior, open(tmp, "w"))
    os.replace(tmp, ppath)
    print(f"m30 now on {sum(1 for x in prior.values() if 'm30' in x)} of {len(prior)} priors · "
          f"{sum(1 for x in prior.values() if x.get('m30_partial'))} partial · "
          f"{B.STATS['ok']} ok / {B.STATS['fail']} failed", flush=True)
    return 0


def main():
    a = sys.argv[1:]
    ym = a[0]
    days = int(a[a.index("--days") + 1]) if "--days" in a else 90
    min_usd = float(a[a.index("--min-usd") + 1]) if "--min-usd" in a else 10_000
    d = os.path.join(HERE, "windows", *ym.split("/"))   # "2025-10" (football) or "mlb/2025-10"
    slate = json.load(open(os.path.join(d, "slate.json")))
    wallets = json.load(open(os.path.join(d, "wallets.json")))
    start = datetime.fromisoformat(slate["start"]).replace(tzinfo=timezone.utc)
    a_ts, b_ts = int((start - timedelta(days=days)).timestamp()), int(start.timestamp())
    ppath = os.path.join(d, "prior.json")
    prior = json.load(open(ppath)) if os.path.exists(ppath) else {}
    if "--backfill-m30" in a:
        return backfill_m30(d, prior, ppath, a_ts, b_ts, "--gate-only" in a)
    todo = [w for w, x in wallets.items() if x["usd"] >= min_usd and w not in prior]
    print(f"{ym}: {len(todo)} wallets traded >= ${min_usd:,.0f} in the window and need a prior "
          f"({len(prior)} done) · prior = {days}d before {slate['start']}", flush=True)
    t0 = time.time()
    n = 0

    def one(w):
        rows, failed = activity(w, a_ts, b_ts)
        s = summarise(rows)
        s["m30"] = last30(rows, b_ts)
        s["partial"] = failed
        return w, s
    for w, s in B.pmap(one, todo, concurrency=2, label="wallets", every=25):
        prior[w] = s
        n += 1
        if n % 50 == 0:
            tmp = ppath + ".tmp"
            json.dump(prior, open(tmp, "w"))
            os.replace(tmp, ppath)
    tmp = ppath + ".tmp"
    json.dump(prior, open(tmp, "w"))
    os.replace(tmp, ppath)
    ok = [s for s in prior.values() if not s.get("partial")]
    gate = sum(1 for s in ok if s["hold"] >= 1.5 and s["pnl"] >= 250_000)
    gate_lo = sum(1 for s in ok if s["hold"] >= 1.5 and s["pnl"] >= 50_000)
    print(f"{len(prior)} priors · {sum(1 for s in prior.values() if s.get('partial'))} partial · "
          f"clear the production gate (1.5% / $250K): {gate} · at $50K: {gate_lo} · "
          f"{B.STATS['ok']} ok / {B.STATS['fail']} failed · {time.time()-t0:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
