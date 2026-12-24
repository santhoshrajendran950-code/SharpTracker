"""Shared plumbing for the provable-profit study. Data (PRIVATE): ~/nl-research/provable/
Polite fetch: waits while the live sweep holds its lock, backs off on 429/5xx."""
import json, os, random, re, time, urllib.request, urllib.error

OUT = os.path.expanduser("~/nl-research/provable")
SWEEP_LOCK = "/tmp/.nightly-sweep.lock"
UA = {"User-Agent": "Mozilla/5.0 (research)", "Accept": "application/json"}
STATS = {"ok": 0, "fail": 0, "r429": 0}


def get(url, tries=6, timeout=40):
    for i in range(tries):
        t0 = time.time()
        while os.path.exists(SWEEP_LOCK) and time.time() - t0 < 600:
            time.sleep(2)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                STATS["ok"] += 1
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code == 429:
                STATS["r429"] += 1
            elif e.code < 500:
                STATS["fail"] += 1
                return None
        except Exception:
            pass
        time.sleep(min(60, 2 ** i + random.random()))
    STATS["fail"] += 1
    return None


SPORTS = {x["sport"] for x in json.load(open(os.path.join(OUT, "raw", "sports.json")))}
DATE = re.compile(r"-(20\d\d-\d\d-\d\d)(?:-|$)")


def game_league(event_slug):
    """League code if the event slug is a single game (league prefix + game date), else None."""
    s = event_slug or ""
    m = DATE.search(s)
    if not m:
        return None
    parts = s[:m.start()].split("-")
    for k in (2, 1):                      # 'atp-doubles', 'lol-wild-rift' style codes first
        c = "-".join(parts[:k])
        if c in SPORTS and len(parts) > k:
            return c
    return None


def game_date(event_slug):
    m = DATE.search(event_slug or "")
    return m.group(1) if m else None


def mask(w):
    return f"{w[:6]}…{w[-4:]}"
