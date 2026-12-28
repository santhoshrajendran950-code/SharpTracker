"""Freshness from trade history, not entry ≈ current.

Long-dated markets can sit at the entry price by coincidence
(PORTING-TO-OTHER-MARKETS.md §4; production/macro.py). Count dollars
actually bought in the window before the cutoff.
"""
from __future__ import print_function

from .v2 import fnum, token_of, ts_of, usdc_of

FRESH_DAYS = 7
FRESH_SHARE = 0.50
STALE_DAYS = 45


def measure(trades, token_id, cutoff_ts, stake, fresh_days=FRESH_DAYS):
    """Dollars bought/sold on this token in the last fresh_days before cutoff."""
    cut = cutoff_ts - fresh_days * 86400
    mine = [r for r in trades if token_of(r) == str(token_id)
            and ts_of(r) <= cutoff_ts]
    buys = [r for r in mine if (r.get("side") or "").upper() == "BUY"]
    net = 0.0
    bought_window = 0.0
    for r in mine:
        ts = ts_of(r)
        if ts < cut:
            continue
        usd = usdc_of(r)
        if (r.get("side") or "").upper() == "BUY":
            net += usd
            bought_window += usd
        else:
            net -= usd
    last_buy = max((ts_of(r) for r in buys), default=0)
    first_buy = min((ts_of(r) for r in buys), default=0)
    new = max(net, 0.0)
    share = min(new / stake, 1.0) if stake else 0.0
    since = (cutoff_ts - last_buy) / 86400.0 if last_buy else None
    age = (cutoff_ts - first_buy) / 86400.0 if first_buy else None
    return {
        "new_usd": new,
        "bought_window": bought_window,
        "fresh_share": share,
        "fresh": share >= FRESH_SHARE,
        "since_buy_days": since,
        "age_days": age,
        "stale": since is not None and since > STALE_DAYS,
        "n_trades": len(mine),
    }


def peak_capital(rows, start_ts, end_ts):
    """Peak capital deployed in [start_ts, end_ts], a bankroll proxy.

    Walks TRADE/SPLIT/MERGE/CONVERSION and tracks running cost basis across
    tokens; peak is the max of the sum of open costs.
    """
    from collections import defaultdict
    shares = defaultdict(float)
    cost = defaultdict(float)
    peak = 0.0
    for row in sorted(rows, key=ts_of):
        ts = ts_of(row)
        if ts < start_ts or ts > end_ts:
            continue
        typ = (row.get("type") or "TRADE").upper()
        token = token_of(row)
        if not token:
            continue
        size, usdc = fnum(row.get("size")), usdc_of(row)
        if typ == "TRADE" and (row.get("side") or "").upper() == "BUY":
            shares[token] += size
            cost[token] += usdc
        elif typ == "TRADE":
            if shares[token] > 0:
                cut = min(size, shares[token])
                cost[token] -= cost[token] * (cut / shares[token])
                shares[token] -= cut
        elif typ == "SPLIT":
            shares[token] += size
            cost[token] += usdc / 2.0 if usdc else 0.0
        elif typ in ("MERGE", "CONVERSION"):
            if shares[token] > 0:
                cut = min(size, shares[token])
                cost[token] -= cost[token] * (cut / shares[token])
                shares[token] -= cut
        peak = max(peak, sum(max(c, 0.0) for c in cost.values()))
    return peak
