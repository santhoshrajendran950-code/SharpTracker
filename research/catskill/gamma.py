"""Gamma event/market helpers. Gamma still pages by offset; data-api does not."""
from __future__ import print_function

import json
from datetime import datetime, timezone

from .http import get, get_gamma_pages

GAMMA = "https://gamma-api.polymarket.com"


def parse_ts(s):
    if not s:
        return None
    s = str(s).strip().replace("Z", "+00:00").replace(" ", "T", 1)
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def parse_prices(m):
    raw = m.get("outcomePrices") or m.get("outcome_prices") or "[]"
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = []
    out = []
    for x in raw or []:
        try:
            out.append(float(x))
        except (TypeError, ValueError):
            out.append(None)
    return out


def parse_outcomes(m):
    raw = m.get("outcomes") or "[]"
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = []
    return list(raw or [])


def parse_tokens(m):
    raw = m.get("clobTokenIds") or m.get("clob_token_ids") or "[]"
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = []
    return [str(x) for x in (raw or [])]


def yes_price(m):
    px = parse_prices(m)
    return px[0] if px else None


def resolved_yes(m):
    """True/False if the YES token settled, else None (still open / unknown)."""
    if not m.get("closed"):
        return None
    px = parse_prices(m)
    if len(px) < 1 or px[0] is None:
        return None
    if px[0] >= 0.99:
        return True
    if px[0] <= 0.01:
        return False
    return None


def events_for_tag(tag, closed=None):
    base = "%s/events?tag_slug=%s" % (GAMMA, tag)
    if closed is True:
        base += "&closed=true"
    elif closed is False:
        base += "&closed=false"
    return get_gamma_pages(base, page=100, max_offset=2000)


def event_by_slug(slug):
    got = get("%s/events?slug=%s" % (GAMMA, slug))
    if isinstance(got, list) and got:
        return got[0]
    return None


def market_record(event, market):
    tokens = parse_tokens(market)
    outcomes = parse_outcomes(market)
    return {
        "event": event.get("slug"),
        "event_id": str(event.get("id") or ""),
        "title": event.get("title") or event.get("slug"),
        "neg": bool(event.get("negRisk") or event.get("neg_risk")),
        "end": event.get("endDate"),
        "condition_id": market.get("conditionId") or market.get("condition_id"),
        "question": market.get("question") or "",
        "outcome_name": market.get("groupItemTitle") or market.get("question") or "",
        "outcomes": outcomes,
        "tokens": tokens,
        "yes_token": tokens[0] if tokens else None,
        "no_token": tokens[1] if len(tokens) > 1 else None,
        "closed": bool(market.get("closed")),
        "yes_won": resolved_yes(market),
        "yes_px": yes_price(market),
        "volume": float(market.get("volumeNum") or market.get("volume") or 0) or 0.0,
    }
