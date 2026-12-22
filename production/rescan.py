"""
Weekly sharp rescan, 2026-12-21 (Santhosh: "a weekly refresh on Monday morning
for a rescan of all polymarket wallets historically, with 5 or more wagers in
the last month and qualifying sharp players").

Which wallets can qualify at all
    The wallet bars are check.py's, imported so they cannot drift: lifetime
    SPORTS hold >= MIN_HOLD (1.5%) and lifetime SPORTS P/L >= MIN_PNL ($250K).
    The v2 SPORTS/all/PNL leaderboard is sorted by P/L and pages by cursor, so
    reading it until P/L drops under MIN_PNL is the COMPLETE set of wallets that
    can clear the P/L bar: every Polymarket wallet, not a sample. (2026-12-21:
    462 wallets have >= $250K, 357 of them also >= 1.5% hold.)

Active
    >= MIN_WAGERS distinct sports markets bought in the last 30 days (any fill
    on a market counts once, maker or taker). "Sports" = the gamma event is
    tagged `sports` and not `esports`; parlays/combos have no event and don't
    count. Tags are cached in rescan-tags.json so a week costs few gamma calls.

Form (shown, not used to qualify)
    Last-30-day P/L and volume, and whether the board would currently call the
    wallet thin (< MIN_MONTH_PNL / MIN_MONTH_VOL) or cold. The board still
    applies those per play; this list is who is worth watching.

Output (in this folder)
    rescan/YYYY-MM-DD.json   the full week's result, every candidate
    sharps-proposed.json     this week's qualifying list
    sharps.json              the LIVE list (written only with --apply, or
                             later by --approve from the proposed list)
    rescan-body.txt          the email: adds, drops, counts
    rescan-status.json       heartbeat for the off-Mac missed-run check

Exit 0 = good run. Exit 1 = the run is not trustworthy (board short, too many
failed lookups); nothing is written over the live list.
"""
import json, os, sys, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import check as chk  # noqa: E402  (pacing, retries, and the wallet bars)

API = "https://data-api.polymarket.com/v2"
GAMMA = "https://gamma-api.polymarket.com/events"
MIN_WAGERS = 5
WINDOW_D = 30
MAX_PAGES = 10            # 10k fills a wallet is plenty to count to 5
MAX_FAIL_FRAC = 0.05      # more failed wallet lookups than this = failed run
SUSPECT_HOLD = 25.0       # P/L that large vs recorded volume is a data artefact
                          # (2026-12-21: Montaigne $293K P/L on $26 volume)
TAGS = os.path.join(HERE, "rescan-tags.json")


def get(url):
    return chk.get(url)


def board():
    """Every wallet with lifetime sports P/L >= MIN_PNL, by cursor."""
    out, url = [], f"{API}/leaderboard?time_period=all&category=sports&sort_by=PNL&limit=1000"
    for _ in range(50):
        d = get(url)
        if not isinstance(d, dict):
            raise RuntimeError("sports leaderboard unreachable")
        rows = d.get("data") or []
        out += rows
        if not rows or float(rows[-1].get("pnl") or 0) < chk.MIN_PNL:
            break
        cur = (d.get("pagination") or {}).get("next_cursor")
        if not cur:
            break
        url = f"{API}/leaderboard?cursor={cur}"
    return [r for r in out if float(r.get("pnl") or 0) >= chk.MIN_PNL]


def month_row(w):
    d = get(f"{API}/leaderboard?time_period=month&category=sports&user={w}")
    if not isinstance(d, dict):
        return None
    r = d.get("data")
    r = r[0] if isinstance(r, list) and r else r
    return r if isinstance(r, dict) else {}


def fills(w, since):
    """(fills, ok, capped): every fill since `since`, maker and taker."""
    rows, url = [], f"{API}/trades?user={w}&start={since}&limit=1000&taker_only=false"
    for _ in range(MAX_PAGES):
        d = get(url)
        if not isinstance(d, dict):
            return rows, False, False
        rows += d.get("data") or []
        cur = (d.get("pagination") or {}).get("next_cursor")
        if not cur or not (d.get("pagination") or {}).get("has_more"):
            return rows, True, False
        url = f"{API}/trades?cursor={cur}"
    return rows, True, True


def classify(slugs, cache):
    """slug -> True if a non-esports sports event. Unknowns looked up 40 at a time."""
    todo = sorted(s for s in slugs if s and s not in cache)
    for i in range(0, len(todo), 40):
        part = todo[i:i + 40]
        evs = get(f"{GAMMA}?{'&'.join('slug=' + s for s in part)}&limit=100")
        if not isinstance(evs, list):
            continue                      # left unknown; retried next week
        got = {e.get("slug"): {t.get("slug") for t in e.get("tags") or []} for e in evs}
        for s in part:
            t = got.get(s)
            if t is not None:
                cache[s] = "sports" in t and "esports" not in t
            # missing from gamma: leave uncached, count as not sports this week
    return cache


def approve():
    """Make this week's proposed list the live one (review mode)."""
    src, dst = os.path.join(HERE, "sharps-proposed.json"), os.path.join(HERE, "sharps.json")
    d = json.load(open(src))
    json.dump(d, open(dst, "w"), indent=1)
    print(f"live list = {len(d['wallets'])} wallets from the {d['meta']['run'][:10]} rescan")
    return 0


def main():
    if "--approve" in sys.argv:
        return approve()
    apply_ = "--apply" in sys.argv
    started = time.time()
    now = datetime.now(timezone.utc)
    since = int(now.timestamp()) - WINDOW_D * 86400
    try:
        cache = json.load(open(TAGS))
    except (FileNotFoundError, ValueError):
        cache = {}

    release = chk.sweep_lock("rescan", wait=1800)   # never sweep beside a board
    if release is None:
        print("FAILED: another sweep held the lock for 30 minutes")
        return 1
    try:
        return run(apply_, started, now, since, cache)
    finally:
        release()


def run(apply_, started, now, since, cache):
    lb = board()
    if len(lb) < 100:      # 462 on 2026-12-21; a tiny board means a broken API
        print(f"FAILED: sports leaderboard returned only {len(lb)} wallets >= ${chk.MIN_PNL:,}")
        return 1
    cands = []
    for r in lb:
        vol = float(r.get("volume") or 0)
        pnl = float(r.get("pnl") or 0)
        hold = pnl / vol * 100 if vol else 0
        if hold >= chk.MIN_HOLD:
            cands.append({"wallet": r["user_id"], "name": r.get("user_name") or r.get("pseudonym") or "",
                          "rank": r.get("rank"), "pnl": round(pnl), "vol": round(vol),
                          "hold": round(hold, 2)})

    def look(c):
        rows, ok, capped = fills(c["wallet"], since)
        return c, rows, ok, capped, month_row(c["wallet"])

    with ThreadPoolExecutor(chk.CONCURRENCY) as ex:
        res = list(ex.map(look, cands))

    slugs = {x.get("event_slug") for _, rows, *_ in res for x in rows}
    classify(slugs, cache)
    failed = 0
    for c, rows, ok, capped, m in res:
        mk = {x.get("condition_id") for x in rows
              if x.get("side") == "BUY" and cache.get(x.get("event_slug")) is True}
        c["wagers_30d"] = len(mk)
        c["capped"] = capped
        c["lookup_ok"] = ok and m is not None
        failed += not c["lookup_ok"]
        m = m or {}
        mp, mv = float(m.get("pnl") or 0), float(m.get("volume") or m.get("vol") or 0)
        c["month_pnl"], c["month_vol"] = round(mp), round(mv)
        c["month_hold"] = round(mp / mv * 100, 2) if mv else None
        c["thin"] = mp < chk.MIN_MONTH_PNL or mv < chk.MIN_MONTH_VOL
        c["cold"] = mv >= chk.FORM_MIN_VOL and (c["month_hold"] or 0) < chk.FORM_MAX_LOSS
        c["suspect"] = c["hold"] > SUSPECT_HOLD
        c["qualifies"] = c["wagers_30d"] >= MIN_WAGERS and not c["suspect"]

    json.dump(cache, open(TAGS, "w"))
    if failed > MAX_FAIL_FRAC * len(cands):
        print(f"FAILED: {failed} of {len(cands)} wallet lookups failed ({chk.fail_detail()})")
        return 1

    day = now.astimezone().strftime("%Y-%m-%d")
    os.makedirs(os.path.join(HERE, "rescan"), exist_ok=True)
    meta = {"run": now.isoformat(timespec="seconds"), "board_wallets": len(lb),
            "candidates": len(cands), "failed_lookups": failed,
            "bars": {"min_hold": chk.MIN_HOLD, "min_pnl": chk.MIN_PNL,
                     "min_wagers_30d": MIN_WAGERS, "window_days": WINDOW_D}}
    json.dump({"meta": meta, "wallets": cands},
              open(os.path.join(HERE, "rescan", f"{day}.json"), "w"), indent=1)
    sharp = {c["wallet"]: c for c in cands if c["qualifies"]}
    json.dump({"meta": meta, "wallets": sharp},
              open(os.path.join(HERE, "sharps-proposed.json"), "w"), indent=1)

    try:
        live = json.load(open(os.path.join(HERE, "sharps.json"))).get("wallets", {})
    except (FileNotFoundError, ValueError):
        live = {}
    adds = [sharp[w] for w in sharp if w not in live]
    drops = [live[w] for w in live if w not in sharp]
    if apply_:
        json.dump({"meta": meta, "wallets": sharp},
                  open(os.path.join(HERE, "sharps.json"), "w"), indent=1)

    def line(c):
        return (f"  {c.get('name') or c['wallet'][:10]:<22} hold {c['hold']:>5.1f}%  "
                f"life ${c['pnl'] / 1e6:>5.2f}M  {c.get('wagers_30d', 0):>4} wagers/30d  "
                f"month ${(c.get('month_pnl') or 0) / 1e3:>+7,.0f}K"
                + ("  (thin)" if c.get("thin") else "") + ("  (cold)" if c.get("cold") else ""))

    inactive = sum(c["wagers_30d"] < MIN_WAGERS for c in cands)
    out = [f"Weekly sharp rescan · {now.astimezone():%a %b %-d %Y %-I:%M %p %Z}",
           "",
           f"Every Polymarket wallet with lifetime sports P/L >= ${chk.MIN_PNL:,.0f}: {len(lb)}",
           f"  of those, lifetime hold >= {chk.MIN_HOLD}%: {len(cands)}",
           f"  of those, {MIN_WAGERS}+ sports wagers in the last {WINDOW_D} days: {len(sharp)}"
           f"  ({inactive} inactive)",
           f"  left out, P/L far above recorded volume (data looks wrong): "
           f"{sum(c['suspect'] and c['wagers_30d'] >= MIN_WAGERS for c in cands)}",
           f"  thin this month (board skips their plays until form returns): "
           f"{sum(c['thin'] for c in sharp.values())}",
           "",
           ("LIVE LIST UPDATED." if apply_ else
            "Proposed only: the live list is unchanged until you approve."),
           "",
           f"New this week ({len(adds)}):"] + [line(c) for c in sorted(adds, key=lambda c: -c['hold'])] + [
           "", f"Dropped this week ({len(drops)}):"] + [line(c) for c in sorted(drops, key=lambda c: -c['hold'])] + [
           "", f"Run took {time.time() - started:.0f}s, {failed} failed lookups."]
    body = "\n".join(out) + "\n"
    open(os.path.join(HERE, "rescan-body.txt"), "w").write(body)
    print(body)
    json.dump({"ok": True, "run": now.astimezone().isoformat(timespec="seconds"), "sharps": len(sharp), "adds": len(adds),
               "drops": len(drops)}, open(os.path.join(HERE, "rescan-status.json"), "w"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
