"""
Market snapshots: futures and moneylines from Polymarket's public API, seeds
and results from ESPN's. No keys needed.

snapshot(event_id) -> everything the app needs to draw and price one event.
Snapshots are rebuilt in the background after TTL; the last good one keeps
being served (with its time) if a source is down.
"""
import gzip
import json
import os
import re
import statistics
import sys
import threading
import time
import unicodedata
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import engine as E
from tournaments import BY_ID, EVENTS, LAYOUTS, OUTRIGHT

HOME = Path(os.environ.get("BRACKETS_HOME", Path.home() / ".bracket-app"))
CACHE = HOME / "cache"
TTL = 300
MAX_SPREAD = 0.10       # wider than this is not a price
MIN_PRICED = 0.6        # share of the field that needs a futures quote
GAMMA = "https://gamma-api.polymarket.com/events/keyset?"
SITE = "https://site.api.espn.com/apis/site/v2/sports/"


def get(url):
    # Polymarket answers 406 to uncompressed requests for pages over 50 events
    req = urllib.request.Request(url, headers={
        "User-Agent": "bracket-app/1.0", "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=25) as r:
        body = r.read()
        return json.loads(gzip.decompress(body) if body[:2] == b"\x1f\x8b" else body)


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s.replace("(fl)", "").replace("&", "and")).strip()


def tid(name):
    return norm(name).replace(" ", "-")


def to_list(v):
    return json.loads(v) if isinstance(v, str) else (v or [])


def quote(m):
    """Price of a market's first outcome, or None if nobody is really quoting."""
    px = to_list(m.get("outcomePrices"))
    if m.get("closed"):
        return float(px[0]) if px and float(px[0]) in (0.0, 1.0) else None
    bid, ask = m.get("bestBid"), m.get("bestAsk")
    if bid and ask and ask - bid <= MAX_SPREAD:
        return (bid + ask) / 2
    if not bid and ask and ask <= 0.02:
        return ask / 4          # no bid at all: below the one-tick floor
    return None


# ---- names ----------------------------------------------------------------
class Names:
    """Resolve 'Bears', 'Chicago Bears', 'Boise State' to one team id."""

    def __init__(self, teams):
        self.alias, clash = {}, set()
        for t in teams:
            for a in {norm(x) for x in t.pop("aliases")} - {""}:
                if self.alias.get(a, t["id"]) != t["id"]:
                    clash.add(a)
                self.alias[a] = t["id"]
        for a in clash:
            del self.alias[a]

    def find(self, label, loose=False):
        n = norm(label)
        if n in self.alias:
            return self.alias[n]
        if loose:       # 'Los Angeles Clippers' for ESPN's 'LA Clippers'
            hit = {i for a, i in self.alias.items() if len(a) > 3 and n.endswith(" " + a)}
            return hit.pop() if len(hit) == 1 else None
        return None


def espn_team(t):
    return {"id": tid(t["displayName"]), "name": t["displayName"],
            "short": t.get("shortDisplayName") or t.get("name") or t["displayName"],
            "color": "#" + t["color"] if re.fullmatch(r"[0-9a-fA-F]{6}", t.get("color") or "") else None,
            "aliases": [t["displayName"], t.get("shortDisplayName"), t.get("name"), t.get("location")]}


# ---- sources --------------------------------------------------------------
_tags = {}


def poly_events(tag):
    """Open events for a tag; the slams share one tennis download."""
    at, out = _tags.get(tag, (0, None))
    if time.time() - at > 120:
        out = _poly_events(tag)
        _tags[tag] = (time.time(), out)
    return out


def _poly_events(tag):
    out, cur = [], None
    for _ in range(20):
        q = {"tag_slug": tag, "closed": "false", "limit": 100}
        if cur:
            q["after_cursor"] = cur
        d = get(GAMMA + urllib.parse.urlencode(q))
        out += d["events"]
        cur = d.get("next_cursor")
        if not cur:
            return out
    return out


def futures(events, pattern):
    if not pattern:
        return None
    hits = [e for e in events if re.search(pattern, e["title"].strip(), re.I)]
    if not hits:
        return None
    e = max(hits, key=lambda e: e.get("volume") or 0)
    return {"title": e["title"].strip(), "slug": e["slug"], "volume": e.get("volume") or 0,
            "q": {m["groupItemTitle"]: quote(m) for m in e["markets"] if m.get("groupItemTitle")
                  and not re.match(r"(Other|Field|Team|Player|Person) ?[A-Z]{0,2}$", m["groupItemTitle"])}}


def pooled(events, pattern):
    """Quotes from every market matching `pattern` (one per conference, say)."""
    q = {}
    for e in events:
        if re.search(pattern, e["title"].strip(), re.I):
            q.update({m["groupItemTitle"]: quote(m) for m in e["markets"] if m.get("groupItemTitle")})
    return q


# ---- sportsbooks (optional) -----------------------------------------------
def odds_api(path, hours):
    """The Odds API with the project's own key, if there is one. Each call
    spends a credit, so answers are kept on disk for `hours`."""
    p = CACHE / ("odds-" + re.sub(r"\W+", "-", path) + ".json")
    if p.exists() and time.time() - p.stat().st_mtime < hours * 3600:
        return json.loads(p.read_text())
    try:
        sys.path.insert(0, str(Path(__file__).parent.parent / "production"))
        from oddskey import get_key
        key = get_key(required=False)
        if not key:
            return []
        d = get(f"https://api.the-odds-api.com/v4/sports/{path}&oddsFormat=decimal&regions=us&apiKey={key}")
    except Exception as x:
        print(f"sportsbooks: {type(x).__name__}", flush=True)   # never the URL: it has the key
        return json.loads(p.read_text()) if p.exists() else []
    CACHE.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d))
    return d


def book_titles(ev, find):
    """Median margin-free title chance across sportsbooks -> ({team: p}, books)."""
    seen, n = {}, 0
    for e in odds_api(OUTRIGHT[ev["book"]] + "/odds/?markets=outrights", 12) if ev.get("book") else []:
        for b in e.get("bookmakers", []):
            q = {o["name"]: 1 / o["price"] for o in b["markets"][0]["outcomes"] if o["price"] > 1}
            if len(q) < 8:
                continue
            n += 1
            for name, p in E.fair(q, 1).items():
                i = find(name)
                if i:
                    seen.setdefault(i, []).append(p)
    return {i: statistics.median(v) for i, v in seen.items() if len(v) > n / 2}, n


def book_moneylines(ev, find):
    """{(a, b): (median margin-free P(a), home, start, books)} for games not yet started."""
    out, now = {}, datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    today = now[:10]
    if not ev.get("book") or not ev["window"][0] <= today <= ev["window"][1]:
        return out
    for g in sorted(odds_api(ev["book"] + "/odds/?markets=h2h", 1), key=lambda g: g["commence_time"]):
        a, b = find(g["home_team"]), find(g["away_team"])
        k = tuple(sorted((a or "", b or "")))
        if not a or not b or k in out or g["commence_time"] <= now or not in_window(g["commence_time"], ev["window"]):
            continue
        ps = []
        for bk in g["bookmakers"]:
            q = {find(o["name"]): 1 / o["price"] for o in bk["markets"][0]["outcomes"]}
            if set(q) == set(k):
                ps.append(E.fair(q, 1)[k[0]])
        if ps:
            out[k] = (statistics.median(ps), a, g["commence_time"], len(ps))
    return out


def blend(*pw):
    """Average (probability, weight) pairs in log-odds."""
    pw = [(p, w) for p, w in pw if p is not None and 0 < p < 1]
    return E.expit(sum(E.logit(p) * w for p, w in pw) / sum(w for _, w in pw)) if pw else None


def in_window(iso, window):
    return bool(iso) and window[0] <= iso[:10] <= window[1]


def moneylines(events, ev, find):
    out = {}
    for e in events:
        if " vs" not in e["title"] or not in_window(e.get("startTime"), ev["window"]):
            continue
        if ev.get("match") and not re.search(ev["match"], e["title"], re.I):
            continue
        for m in e["markets"]:
            names = to_list(m.get("outcomes"))
            if m.get("sportsMarketType") != "moneyline" or len(names) != 2 or m.get("closed"):
                continue
            a, b, q = find(names[0]), find(names[1]), quote(m)
            if a and b and a != b and q and 0 < q < 1:
                old = out.get(tuple(sorted((a, b))))
                if old and old["start"] <= e["startTime"]:
                    continue        # price the next game, not a later one
                out[tuple(sorted((a, b)))] = {
                    "p": q if a < b else 1 - q, "home": b, "live": bool(e.get("live")),
                    "start": e["startTime"], "slug": e["slug"]}
    return out


def cached(name, fn):
    p = CACHE / name
    if p.exists():
        return json.loads(p.read_text())
    v = fn()
    if v:
        CACHE.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp%d" % threading.get_ident())
        tmp.write_text(json.dumps(v))
        tmp.replace(p)
    return v


def day_games(path, d):
    """[(name_a, name_b, winner_index)] for finished postseason games on one day."""
    out = []
    for e in get(f"{SITE}{path}/scoreboard?dates={d:%Y%m%d}&limit=200").get("events", []):
        for c in e.get("competitions", []):
            t = c.get("competitors", [])
            if (e.get("season") or {}).get("type") == 3 and len(t) == 2 \
                    and c.get("status", e["status"])["type"].get("completed") \
                    and t[0].get("winner") != t[1].get("winner"):
                out.append([t[0]["team"]["displayName"], t[1]["team"]["displayName"],
                            0 if t[0].get("winner") else 1])
    return out


def results(ev, find):
    """{(a, b): (wins_a, wins_b)} inside the tournament window."""
    wins, today = {}, datetime.now(timezone.utc).date()
    d, end = date.fromisoformat(ev["window"][0]), date.fromisoformat(ev["window"][1])
    while ev["espn"] and d <= min(end, today):
        if d < today - timedelta(days=2):
            # one row minimum so an empty day is cached too
            rows = cached(f"games-{ev['id']}-{d}.json",
                          lambda: {"rows": day_games(ev["espn"], d)})["rows"]
        else:
            rows = day_games(ev["espn"], d)
        for x, y, w in rows:
            a, b = find(x), find(y)
            if a and b:
                k = tuple(sorted((a, b)))
                won = [a, b][w]
                wa, wb = wins.get(k, (0, 0))
                wins[k] = (wa + (won == k[0]), wb + (won == k[1]))
        d += timedelta(days=1)
    return wins


def team_list(ev):
    return cached("teams-%s.json" % ev["id"], lambda: [espn_team(t["team"]) for t in
                  get(f"{SITE}{ev['espn']}/teams?limit=500")["sports"][0]["leagues"][0]["teams"]])


def standings(ev):
    """Teams with conference, division, seed and winning percentage."""
    d = get(f"https://site.api.espn.com/apis/v2/sports/{ev['espn']}/standings?level=3")
    out = []

    def walk(node, conf, div):
        conf = ev["groups"].get(node.get("name"), conf)
        for e in node.get("standings", {}).get("entries", []):
            st = {s["name"]: s.get("value") for s in e["stats"]}
            t = espn_team(e["team"])
            t.update(section=conf, division=node["name"], seed=int(st.get("playoffSeed") or 99),
                     pct=st.get("winPercent"), points=st.get("points"))
            out.append(t)
        for c in node.get("children", []):
            walk(c, conf, div)
    walk(d, None, None)
    return out


def nhl_seeds(teams):
    """Division 1-2-3 plus two wild cards, on the seed numbers LAYOUTS uses."""
    out = {}
    for conf in ("East", "West"):
        side = sorted((t for t in teams if t["section"] == conf),
                      key=lambda t: (-(t["points"] or 0), t["seed"]))
        divs = {}
        for t in side:
            divs.setdefault(t["division"], []).append(t)
        one, two = sorted(divs.values(), key=lambda v: side.index(v[0]))
        wild = [t for t in side if t not in one[:3] + two[:3]][:2]
        for seed, t in zip((1, 3, 5, 2, 4, 6, 7, 8), one[:3] + two[:3] + wild):
            out[(conf, seed)] = t["id"]
    return out


def cfp_field(ev):
    """The 12 seeded teams, pinned to disk once the bracket is set."""
    def load():
        seeds = {}
        d = get(f"{SITE}{ev['espn']}/scoreboard?seasontype=3&week=1&dates={ev['season']}")
        for e in d.get("events", []):
            c = e["competitions"][0]
            if not any("College Football Playoff" in (n.get("headline") or "") for n in c.get("notes", [])):
                continue
            for t in c["competitors"]:
                k = (t.get("curatedRank") or {}).get("current") or 99
                if k <= 12 and t["team"]["displayName"] != "TBD":
                    seeds[k] = dict(espn_team(t["team"]), seed=k, section="CFP")
        return [seeds[k] for k in sorted(seeds)] if len(seeds) == 12 else None
    return cached(f"cfp-field-{ev['season']}.json", load)


# ---- snapshot -------------------------------------------------------------
def build(ev):
    notes, field_note, teams, seeds = [], None, [], {}
    events = poly_events(ev["tag"]) if ev["tag"] else []
    title = futures(events, ev["title"])
    layout = LAYOUTS.get(ev.get("layout"))

    if ev["id"] == "cfp":
        teams = cfp_field(ev) or []
        if not teams:
            layout = None
            notes.append("The official field isn't set yet.")
        seeds = {("CFP", t["seed"]): t["id"] for t in teams}
    elif layout:
        teams = standings(ev)
        colors = {t["id"]: t["color"] for t in team_list(ev)}
        for t in teams:
            t["color"] = t["color"] or colors.get(t["id"])
        if ev["id"] == "nhl":
            seeds = nhl_seeds(teams)
        else:
            seeds = {(t["section"], t["seed"]): t["id"] for t in teams}
        field_note = ("Last season's final seeds. Change any slot." if ev["id"] == "mlb"
                      else "Seeded from today's standings. Change any slot.")
    elif ev["espn"] and title:
        teams = team_list(ev)
    names = Names(teams)
    by_id = {t["id"]: t for t in teams}
    college = ev["id"] in ("cfp", "ncaam")

    def find(label):
        return names.find(label, loose=not college)

    def prices(f, add=False):
        out = {}
        for label, q in (f or {}).get("q", {}).items():
            i = find(label)
            if not i and add and q is not None:
                i = tid(label)
                # tennis: surname on the board, full name elsewhere
                short = label.split(" ", 1)[-1] if ev["tag"] == "tennis" else label
                by_id[i] = {"id": i, "name": label, "short": short, "color": None}
                names.alias[norm(label)] = i
            if i and q is not None:
                out[i] = q
        return out

    T = prices(title, add=not layout)
    M = prices(futures(events, ev.get("make")))
    C, src = {}, [title] if title else []
    for pat in (ev.get("section") or {}).values():
        f = futures(events, pat)
        C.update(prices(f))
        src += [f] if f else []
    market = dict(T)
    tot = sum(T.values()) or 1
    books, nbooks = book_titles(ev, find)
    if books and sum(i in books for i in T if T[i] > 0) >= MIN_PRICED * sum(q > 0 for q in T.values()):
        # zero on Polymarket means settled; the books just haven't removed the team
        T = {i: (blend((q / tot, 1), (books.get(i), 1)) if q > 0 else 0) for i, q in T.items()}
    else:
        books, nbooks = {}, 0
    adv = {r: prices({"q": pooled(events, pat)}) for r, pat in (ev.get("advance") or {}).items()}
    if not layout:          # only teams somebody quotes
        by_id = {i: by_id[i] for i in T}

    book = sum(T.values()) or 1
    ml = moneylines(events, ev, find) if ev["window"] else {}
    for k, (p, home, start, n) in (book_moneylines(ev, find) if ev["window"] else {}).items():
        x = ml.get(k)
        if x and x["live"]:
            continue                # in play: only the exchange is current
        ml[k] = {"p": blend((p, 1), (x and x["p"], 1)), "home": home, "live": False, "start": start,
                 "books": n, "slug": x and x["slug"]}
    res = results(ev, find) if ev["window"] else {}

    if layout:
        field = [seeds.get(s) if s else None for s in layout.slots]
        size = None
    else:
        live = sorted((i for i in T if T[i] > 0), key=lambda i: -T[i])
        size = next((n for n in (32, 16, 8, 4) if len(live) >= n), 4)
        layout = E.custom_layout(size, ev["best_of"])
        field = [live[s - 1] if s <= len(live) else None for _, s in layout.slots]
        if live:
            field_note = (f"The top {size} by title odds, as a starting point. "
                          "Change any slot, or paste the real draw once it's out.")

    on = [t for t in field if t]
    estimated = False
    strength, miss, default, used = {}, 0, 0.0, {}
    if on and sum(t in T for t in on) >= MIN_PRICED * len(on):
        def given_in(q, i):
            """Futures also price missing the playoffs. Divide that out, leaning
            on an average team when the chance of getting in is tiny."""
            return (q + 0.005 * 0.3 / len(on)) / (M[i] + 0.005) if i in M and q else q
        tt = {i: given_in(q, i) for i, q in T.items()}
        last = len(layout.rounds) - 1
        targets = {r: {i: min(given_in(q, i), 1) for i, q in v.items()} for r, v in adv.items()}
        if C:
            targets[last - 1] = {i: given_in(q, i) for i, q in C.items()}
        targets[last] = tt
        strength, miss, used = E.fit(layout, field, targets, ev["home"], ml, res)
        place = E.line_up({i: strength[i] for i in on}, tt)
        for i in by_id:
            if i not in strength and tt.get(i):
                strength[i] = place(tt[i])
        default = min(strength.values()) - 0.3
    elif on and all(by_id[i].get("pct") for i in on):
        estimated = True
        strength = {i: 0.6 * E.logit(t["pct"]) for i, t in by_id.items() if t.get("pct")}
        notes.append("Futures aren't properly quoted yet, so prices are estimates from "
                     "last season's records.")
    if title and not estimated and title["volume"] < 50_000:
        notes.append("This futures market is thin. Treat the prices as rough.")

    started = bool(ev["window"]) and str(datetime.now(timezone.utc).date()) >= ev["window"][0]
    for i, t in by_id.items():
        t.update(title=(T[i] / book if i in T else None),
                 out=T.get(i) == 0 and (started or i not in on), priced=i in strength)
    return {"id": ev["id"], "name": ev["name"], "at": time.time(), "teams": by_id,
            "layout": layout, "size": size, "field": field, "strength": strength,
            "default": default, "home": ev["home"], "best_of": ev["best_of"],
            "ml": ml, "results": res, "miss": miss, "used": used, "books": nbooks,
            "title_poly": {i: q / tot for i, q in market.items()}, "title_books": books, "estimated": estimated,
            "notes": notes, "field_note": field_note, "available": bool(on) or ev["id"] == "other",
            "sources": [{"title": f["title"], "volume": f["volume"],
                         "url": "https://polymarket.com/event/" + f["slug"]} for f in src]}


_snaps, _locks = {}, {e["id"]: threading.Lock() for e in EVENTS}
_errors = {}


def _refresh(eid):
    with _locks[eid]:
        s = _snaps.get(eid)
        if s and time.time() - s["at"] < TTL:
            return s
        if time.time() - _errors.get(eid, 0) < 30:
            return s            # just failed: don't hammer the source
        try:
            _snaps[eid] = build(BY_ID[eid])
            _errors.pop(eid, None)
        except Exception as x:
            _errors[eid] = time.time()
            print(f"{eid}: refresh failed: {type(x).__name__}: {x}", flush=True)
        return _snaps.get(eid)


def snapshot(eid):
    s = _snaps.get(eid)
    if not s:
        return _refresh(eid)
    if time.time() - s["at"] > TTL and not _locks[eid].locked():
        threading.Thread(target=_refresh, args=(eid,), daemon=True).start()
    return s


if __name__ == "__main__":      # python3 feeds.py nfl cfp: print what would be priced
    import sys
    for eid in sys.argv[1:] or [e["id"] for e in EVENTS]:
        t0 = time.time()
        s = build(BY_ID[eid])
        print(f"== {eid} {time.time()-t0:.1f}s available={s['available']} miss={s['miss']:.4f} "
              f"ml={len(s['ml'])} results={s['results']} {s['notes']}")
        if not any(s["field"]):
            continue
        reach = E.Pricer(s["layout"], s["field"], s["strength"], s["home"], s["ml"],
                         s["results"], default=s["default"]).reach()
        for i, t in enumerate(s["field"]):
            if t:
                x = s["teams"][t]
                print(f"  {str(s['layout'].slots[i]):14} {x['name']:26} s={s['strength'].get(t, 0):+.2f} "
                      f"title mkt={x['title'] if x['title'] is None else round(x['title'], 4)} model={reach[-1].get(t, 0):.4f}")
