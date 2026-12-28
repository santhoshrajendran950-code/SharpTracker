"""Polymarket Data API v2, cursor-paged.

v1 (`/positions`, `/activity`, `/v1/leaderboard`, `/trades`, `/holders`)
answers 410 since 2026-11-02. Every call here hits `/v2/` and follows
`pagination.next_cursor`. Rows stay snake_case as the API serves them;
helpers also expose the v1 names the rest of SharpTracker already uses.
"""
from __future__ import print_function

from urllib.parse import urlencode

from .http import get

BASE = "https://data-api.polymarket.com/v2"
PAGE = 500
MAX_PAGES = 200


def _qs(params):
    clean = {k: v for k, v in params.items() if v is not None and v != ""}
    return urlencode(clean, doseq=True)


def page(path, params, max_pages=MAX_PAGES):
    """Walk a v2 list route. Returns (rows, failed, truncated)."""
    rows, cursor, pages = [], None, 0
    params = dict(params)
    params.setdefault("limit", PAGE)
    while pages < max_pages:
        q = dict(params)
        if cursor:
            q["cursor"] = cursor
            q.pop("limit", None)  # cursor carries the page size
        js = get("%s/%s?%s" % (BASE, path.lstrip("/"), _qs(q)))
        if not isinstance(js, dict):
            return rows, True, False
        data = js.get("data")
        if data is None:
            data = []
        if not isinstance(data, list):
            return rows, True, False
        rows.extend(data)
        pages += 1
        pag = js.get("pagination") or {}
        cursor = pag.get("next_cursor")
        if not cursor or not pag.get("has_more", bool(cursor)):
            return rows, False, False
        if not data:
            return rows, False, False
    return rows, False, True


def one(path, params):
    """Unpaged v2 object route (`data` is a dict or list). None on failure."""
    js = get("%s/%s?%s" % (BASE, path.lstrip("/"), _qs(params)))
    if not isinstance(js, dict):
        return None
    return js.get("data")


def trades(condition=None, user=None, taker_only=False, start=1, end=None,
           filter_amount=None, event_id=None):
    params = {
        "condition": condition,
        "user": user,
        "taker_only": "false" if taker_only is False else "true",
        "start": start,
        "end": end,
        "event_id": event_id,
        "limit": PAGE,
    }
    if filter_amount is not None:
        params["filter_type"] = "CASH"
        params["filter_amount"] = filter_amount
    return page("trades", params)


def activity(user, condition=None, start=1, end=None, type_=None, event_id=None):
    return page("activity", {
        "user": user,
        "condition": condition,
        "event_id": event_id,
        "start": start,
        "end": end,
        "type": type_,
        "sort_direction": "ASC",
        "limit": PAGE,
    })


def positions(user, status="CLOSED", condition=None):
    return page("positions", {
        "user": user,
        "status": status,
        "condition": condition,
        "limit": 100,
    })


def holders(condition, include_pnl=False, limit=100):
    params = {"condition": condition, "limit": min(limit, 100 if include_pnl else 1000)}
    if include_pnl:
        params["include_pnl"] = "true"
    return page("holders", params)


def user_pnl(user, interval="all"):
    return one("user-pnl", {"user": user, "interval": interval, "fidelity": "1d"})


def resolutions(condition=None, event_id=None):
    params = {}
    if condition:
        params["condition"] = condition
    if event_id:
        params["event_id"] = event_id
    data = one("resolutions", params)
    return data if isinstance(data, list) else None


def prices_history(token_id, start=None, end=None, as_of=None, interval=None):
    params = {"token_id": token_id, "start": start, "end": end,
              "as_of": as_of, "interval": interval}
    return page("prices-history", params, max_pages=20)


def wallet_of(row):
    return (row.get("proxy_wallet") or row.get("proxyWallet")
            or row.get("user") or "")


def ts_of(row):
    try:
        return int(row.get("timestamp") or 0)
    except (TypeError, ValueError):
        return 0


def fnum(x):
    try:
        return float(x or 0)
    except (TypeError, ValueError):
        return 0.0


def usdc_of(row):
    if row.get("usdc_size") is not None:
        return abs(fnum(row.get("usdc_size")))
    if row.get("usdcSize") is not None:
        return abs(fnum(row.get("usdcSize")))
    return abs(fnum(row.get("size")) * fnum(row.get("price")))


def token_of(row):
    return str(row.get("token_id") or row.get("asset") or "")


def condition_of(row):
    return row.get("condition_id") or row.get("conditionId") or ""
