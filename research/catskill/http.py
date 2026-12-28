"""Counted HTTP for gamma and Data API v2.

A failed call returns None and increments STATS['fail']. Callers must print
N/M; a silent miss looks like "no signal" (research/lib/btlib.py rule 2).
Never takes the live sweep lock; waits while a board holds it.
"""
from __future__ import print_function

import json
import os
import subprocess
import threading
import time
from urllib.parse import urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
PROD = os.path.normpath(os.path.join(HERE, "..", "..", "production"))

RETRIES, BACKOFF = 5, 0.4
SWEEP_LOCK = "/tmp/.nightly-sweep.lock"
LOCK_POLL, LOCK_MAX = 2.0, 600.0

STATS = {"ok": 0, "fail": 0, "unreachable": 0, "throttled": 0, "lock_waits": 0}
_slock = threading.Lock()
_FETCHER = None  # tests inject a callable(url) -> parsed JSON or None


def set_fetcher(fn):
    """Replace the network with a fake. Pass None to restore curl."""
    global _FETCHER
    _FETCHER = fn


def reset_stats():
    for k in STATS:
        STATS[k] = 0


def _bump(key, n=1):
    with _slock:
        STATS[key] = STATS.get(key, 0) + n


def wait_for_sweep():
    if _FETCHER is not None:
        return
    if not os.path.exists(SWEEP_LOCK):
        return
    t0 = time.time()
    _bump("lock_waits")
    while os.path.exists(SWEEP_LOCK) and time.time() - t0 < LOCK_MAX:
        time.sleep(LOCK_POLL)


def _pace(url):
    if _FETCHER is not None:
        return
    try:
        import sys
        if PROD not in sys.path:
            sys.path.insert(0, PROD)
        import pace
        pace.wait(url)
    except Exception:
        pass


def _penalize():
    try:
        import sys
        if PROD not in sys.path:
            sys.path.insert(0, PROD)
        import pace
        pace.penalize()
    except Exception:
        pass


def get(url, retries=RETRIES, timeout=30):
    """GET url, parse JSON. None on failure. v1 URLs are refused: they 410."""
    host_path = urlsplit(url)
    if host_path.netloc == "data-api.polymarket.com" and not host_path.path.startswith("/v2/"):
        raise RuntimeError(
            "Data API v1 retired 2026-11-02; call /v2/ directly (%s)" % url)
    if "goldsky" in url or "subgraph" in url:
        raise RuntimeError("Goldsky subgraphs were deprecated Apr 2026: %s" % url)

    if _FETCHER is not None:
        got = _FETCHER(url)
        _bump("ok" if got is not None else "fail")
        return got

    wait_for_sweep()
    last_code = ""
    for a in range(retries + 1):
        _pace(url)
        p = subprocess.run(
            ["curl", "-sS", "--compressed", "--max-time", str(timeout),
             "-w", "\n%{http_code}", url],
            capture_output=True, text=True)
        body, _, code = p.stdout.rpartition("\n")
        last_code = code
        if code == "200":
            _bump("ok")
            try:
                return json.loads(body)
            except ValueError:
                _bump("fail")
                return None
        if code == "429":
            _bump("throttled")
            _penalize()
            if a < retries:
                time.sleep(BACKOFF * (2 ** a))
                continue
        if code == "000" and a >= 1:
            _bump("fail")
            _bump("unreachable")
            return None
        if a >= retries:
            break
        time.sleep(BACKOFF)
    _bump("fail")
    if last_code == "000":
        _bump("unreachable")
    return None


def get_gamma_pages(base, page=100, max_offset=2000):
    """gamma-api caps `limit` at 100 and `offset` at 2000. Records holes."""
    out, holes, off = [], [], 0
    while off <= max_offset:
        sep = "&" if "?" in base else "?"
        got = get("%s%slimit=%d&offset=%d" % (base, sep, page, off))
        if got is None:
            holes.append("offset %d" % off)
            break
        if not isinstance(got, list):
            holes.append("offset %d: non-list" % off)
            break
        out.extend(got)
        if len(got) < page:
            return out, holes
        off += page
        if off > max_offset:
            holes.append("offset cap %d" % max_offset)
            break
    return out, holes
