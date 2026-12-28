"""Two-sided books and neg-risk hedges.

A wallet holding both sides of one market is running a book, not expressing
a view (PORTING-TO-OTHER-MARKETS.md §3; EXP-038: removed as market makers).
YES on two mutually exclusive outcomes of a neg-risk event is a hedge, not
a stack (macro.resolve_hedges). If one leg is >= DOMINANT of the money that
leg is kept and flagged; otherwise the race is dropped.
"""
from __future__ import print_function

from collections import defaultdict

DOMINANT = 0.75  # same as production/macro.py


def two_sided_markets(legs):
    """condition_ids where this wallet holds both YES and NO."""
    by = defaultdict(set)
    for leg in legs:
        side = (leg.get("side") or leg.get("outcome") or "").lower()
        by[leg.get("condition_id")].add(side)
    return {cid for cid, sides in by.items() if "yes" in sides and "no" in sides}


def is_market_maker(legs):
    """True if the wallet holds both sides of any scored market."""
    return bool(two_sided_markets(legs))


def resolve_event(legs, neg):
    """Keep a directional view for one wallet in one event.

    Returns (kept_legs, flag) where flag is '', 'hedged', or 'HEDGE'.
    """
    if not legs:
        return [], ""
    by_mkt = defaultdict(set)
    for leg in legs:
        by_mkt[leg.get("condition_id")].add((leg.get("side") or "").lower())
    conflict = any(len(s) > 1 for s in by_mkt.values())
    if neg:
        yes_mkts = {leg["condition_id"] for leg in legs
                    if (leg.get("side") or "").lower() == "yes"}
        conflict = conflict or len(yes_mkts) > 1
    if not conflict:
        return list(legs), ""
    total = sum(float(leg.get("stake") or 0) for leg in legs)
    top = max(legs, key=lambda l: float(l.get("stake") or 0))
    if total and float(top.get("stake") or 0) / total >= DOMINANT:
        return [top], "hedged"
    return [], "HEDGE"


def drop_mm_wallets(legs_by_wallet):
    """Remove wallets that two-side any market. Returns (kept, removed)."""
    kept, removed = {}, []
    for wallet, legs in legs_by_wallet.items():
        if is_market_maker(legs):
            removed.append(wallet)
        else:
            kept[wallet] = legs
    return kept, removed
