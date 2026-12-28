#!/usr/bin/env python3
"""
Email Santhosh each time a followed wallet places a bet (first: GetsOnBase).

Run once a minute by launchd (com.nightlyline.followwatch via run-followwatch.sh).
Each run: read the wallet's newest TRADE rows from data-api /v2/activity, fold
fills into bets, and write one email body per bet that is ready to send.

One bet = one wallet buying (or selling) one outcome token. A resting order
fills in many small pieces (GetsOnBase's median bet is ~35 fills over ~5 min),
so fills on the same token and side join the same bet while they keep coming.
A bet is emailed once, as soon as either
    - no new fill for QUIET_S seconds, or
    - FIRST_WAIT_S seconds have passed since its first fill,
whichever is first. Fills that arrive after the email fold into it; if they
at least double the bet, one follow-up "added" email goes out (ADD_EMAIL), and
nothing more for that bet. The same token and side again after REOPEN_S of silence
is a new bet.

From the Nov-Dec 2026 history (68 bets, 2,404 fills): within 2 min of the first
fill ~80% of the bet's dollars have filled (median), within 5 min ~100%.

Catch-up: bets whose first fill is older than LATE_S when first seen (the Mac
was asleep, or the job was off) go out together in one "missed" email instead
of one each.

Output for run-followwatch.sh (one line per email on stdout):
    MAIL<TAB><subject><TAB><body file>
State: followwatch-state.json. Log: followwatch.log (via the shell wrapper).
    python3 followwatch.py            normal run
    python3 followwatch.py --seed     mark everything current as already sent
    python3 followwatch.py --dry      print what would be sent, change nothing
"""
import json, os, sys, time, urllib.parse, urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

WALLETS = {"0x018d6c652ca2f1d428a1186faafcf03b537eac8a": "GetsOnBase"}
API = "https://data-api.polymarket.com/v2/activity"
QUIET_S = 60          # email once the fills pause this long ...
FIRST_WAIT_S = 120    # ... or this long after the first fill, whichever first
REOPEN_S = 6 * 3600   # same token/side after this much silence = a new bet
LATE_S = 30 * 60      # first seen this late = sleep/outage catch-up
LOOKBACK_S = 2 * 86400  # how far back a run reads if state is older (cap)
KEEP_S = 7 * 86400    # forget bets this old
ADD_EMAIL = True      # one follow-up email if a bet at least doubles after its email
PAGE = 500
STATE = "followwatch-state.json"
ET = ZoneInfo("America/New_York")
HERE = os.path.dirname(os.path.abspath(__file__))


def get(url, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except Exception as e:
            err = e
            time.sleep(3 * (i + 1))
    raise RuntimeError(f"data-api failed: {err}")


def fills_since(wallet, start):
    """Every TRADE row since `start`, all pages. Filters are resent with the
    cursor: data-api silently stops paging if they are dropped."""
    rows, cur = [], None
    while True:
        q = {"user": wallet, "type": "TRADE", "start": int(start), "limit": PAGE}
        if cur:
            q["cursor"] = cur
        js = get(API + "?" + urllib.parse.urlencode(q))
        page = js.get("data") or []
        rows += page
        pg = js.get("pagination") or {}
        cur = pg.get("next_cursor")
        if not page or not cur or not pg.get("has_more"):
            break
    return rows


def american(p):
    if not p or p <= 0 or p >= 1:
        return ""
    return f"{-round(100 * p / (1 - p)):+d}" if p >= 0.5 else f"+{round(100 * (1 - p) / p)}"


def et(ts):
    return datetime.fromtimestamp(ts, ET).strftime("%a %b %-d %-I:%M:%S %p %Z")


def describe(b, now):
    avg = b["usdc"] / b["shares"] if b["shares"] else 0
    verb = "BUY" if b["side"] == "BUY" else "SELL"
    lines = [
        f"{b['name']} {verb}: {b['outcome']}  ·  {b['title']}",
        f"  Size so far: ${b['usdc']:,.0f}  ({b['shares']:,.0f} shares, {b['n']} fill{'s' if b['n'] != 1 else ''})",
        f"  Avg price: {avg * 100:.1f}¢  ({american(avg)})   last fill {b['last_px'] * 100:.1f}¢",
        f"  First fill: {et(b['first'])}  ({(now - b['first']) / 60:.0f} min ago)",
        f"  Last fill:  {et(b['last'])}",
        f"  https://polymarket.com/event/{b['event_slug']}" if b.get("event_slug") else "",
    ]
    return "\n".join(l for l in lines if l)


def main():
    seed, dry = "--seed" in sys.argv, "--dry" in sys.argv
    os.chdir(HERE)
    st = json.load(open(STATE)) if os.path.exists(STATE) else {"bets": {}, "last_run": 0}
    now = time.time()
    bets = st["bets"]
    start = max(st.get("last_run", 0) - REOPEN_S, now - LOOKBACK_S)

    seen_tx = set()
    for wallet, name in WALLETS.items():
        rows = fills_since(wallet, start)
        for r in sorted(rows, key=lambda r: r["timestamp"]):
            if r.get("type") != "TRADE":
                continue
            fid = (r["transaction_hash"], r["token_id"], r["side"], r["size"])
            if fid in seen_tx:
                continue
            seen_tx.add(fid)
            # open bet for this token/side, unless it went quiet REOPEN_S ago
            key = None
            for k, b in bets.items():
                if (b["wallet"] == wallet and b["token"] == r["token_id"] and b["side"] == r["side"]
                        and r["timestamp"] - b["last"] <= REOPEN_S and r["timestamp"] >= b["first"]):
                    key = k
            if key is None:
                key = f"{wallet[:10]}:{r['token_id'][-12:]}:{r['side']}:{r['timestamp']}"
                bets[key] = {"wallet": wallet, "name": name, "token": r["token_id"],
                             "side": r["side"], "title": r.get("title", ""),
                             "outcome": r.get("outcome", ""), "event_slug": r.get("event_slug", ""),
                             "first": r["timestamp"], "last": r["timestamp"], "n": 0,
                             "usdc": 0.0, "shares": 0.0, "fills": [], "sent": seed,
                             "seen_at": now}
            b = bets[key]
            tag = f"{r['transaction_hash']}:{r['size']}"
            if tag in b["fills"]:
                continue                      # re-read on overlap: counted already
            b["fills"].append(tag)
            b["n"] += 1
            b["usdc"] += float(r["usdc_size"])
            b["shares"] += float(r["size"])
            b["last"] = max(b["last"], r["timestamp"])
            b["last_px"] = float(r["price"])
            if b["sent"] and not seed:
                b["after_email"] = b.get("after_email", 0) + float(r["usdc_size"])

    live, late = [], []
    for k, b in sorted(bets.items(), key=lambda kv: kv[1]["first"]):
        if b["sent"]:
            continue
        ready = now - b["last"] >= QUIET_S or now - b["first"] >= FIRST_WAIT_S
        if not ready:
            continue
        (late if b["seen_at"] - b["first"] > LATE_S else live).append((k, b))

    out = []
    for k, b in sorted(bets.items(), key=lambda kv: kv[1]["first"]):
        add = b.get("after_email", 0)
        if (ADD_EMAIL and b["sent"] and not b.get("add_sent") and add > 0
                and add >= b["usdc"] - add and now - b["last"] >= QUIET_S):
            f = f"followwatch-body-{len(out)}.txt"
            avg = b["usdc"] / b["shares"] if b["shares"] else 0
            subj = (f"{b['name']} added: {b['outcome']} now ${b['usdc']:,.0f} "
                    f"(+${add:,.0f}) · {b['title']}")
            body = (f"{b['name']} added ${add:,.0f} to a bet you were emailed about; "
                    f"it more than doubled.\n\n" + describe(b, now)
                    + "\n\nThis is the only follow-up for this bet.")
            out.append((subj, f, body, [k], "add_sent"))
    for k, b in live:
        f = f"followwatch-body-{len(out)}.txt"
        avg = b["usdc"] / b["shares"] if b["shares"] else 0
        subj = (f"{b['name']} bet: {b['outcome']} {american(avg)} · ${b['usdc']:,.0f} · {b['title']}")
        body = describe(b, now) + ("\n\nMore fills on this bet after this email are logged, not emailed.")
        out.append((subj, f, body, [k], "sent"))
    if late:
        f = f"followwatch-body-{len(out)}.txt"
        names = sorted({b["name"] for _, b in late})
        subj = f"{'/'.join(names)}: {len(late)} bet(s) placed while the watcher was off"
        body = ("These bets were placed while the Mac was asleep or the watcher wasn't running,\n"
                "so they are bundled here instead of one email each. Check prices before following.\n\n"
                + "\n\n".join(describe(b, now) for _, b in late))
        out.append((subj, f, body, [k for k, _ in late], "sent"))

    for subj, f, body, keys, flag in out:
        if dry:
            print(f"--- {subj}\n{body}\n")
            continue
        open(f, "w").write(body + "\n")
        print(f"MAIL\t{subj}\t{f}")
        for k in keys:
            bets[k][flag] = True
            bets[k][flag + "_at"] = now

    if dry:
        return
    for k in [k for k, b in bets.items() if now - b["last"] > KEEP_S]:
        del bets[k]
    st["last_run"] = now
    tmp = STATE + ".tmp"
    json.dump(st, open(tmp, "w"), indent=1)
    os.replace(tmp, STATE)


if __name__ == "__main__":
    main()
