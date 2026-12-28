"""Forecast-vs-entry skill: log-loss advantage and Brier skill.

EXP-038: a position shows a direction and a price, not a probability, so
the implied forecast is the entry price moved 5 points toward the side
taken. Prices are capped to [.05, .95]. Score is the log-loss advantage
over the entry price, stake-weighted, one score per race. Brier skill is
reported beside it for category reuse. P/L is not a pass condition.
"""
from __future__ import print_function

import math
import random
from collections import defaultdict

PX_LO, PX_HI = 0.05, 0.95
FORECAST_SHIFT = 0.05


def clip_px(p):
    try:
        p = float(p)
    except (TypeError, ValueError):
        return None
    if p != p:  # NaN
        return None
    return min(PX_HI, max(PX_LO, p))


def implied_forecast(entry, shift=FORECAST_SHIFT):
    """Move `shift` toward the side taken. `entry` is the price of that side."""
    p = clip_px(entry)
    if p is None:
        return None
    return clip_px(p + shift)


def logloss(p, won):
    p = clip_px(p)
    if p is None:
        return None
    p_out = p if won else (1.0 - p)
    return -math.log(p_out)


def logloss_advantage(entry, won, shift=FORECAST_SHIFT):
    """Market log-loss minus wallet log-loss. Positive = wallet beat the price."""
    m = clip_px(entry)
    f = implied_forecast(entry, shift=shift)
    if m is None or f is None:
        return None
    return logloss(m, won) - logloss(f, won)


def brier(p, won):
    p = clip_px(p)
    if p is None:
        return None
    y = 1.0 if won else 0.0
    return (p - y) ** 2


def brier_skill(entry, won, shift=FORECAST_SHIFT):
    """Market Brier minus wallet Brier. Positive = wallet beat the price."""
    m = clip_px(entry)
    f = implied_forecast(entry, shift=shift)
    if m is None or f is None:
        return None
    return brier(m, won) - brier(f, won)


def side_won(side, yes_won):
    if yes_won is None:
        return None
    s = (side or "").lower()
    if s in ("yes", "y"):
        return bool(yes_won)
    if s in ("no", "n"):
        return not bool(yes_won)
    return None


def score_leg(leg, shift=FORECAST_SHIFT):
    """Attach skill fields to one scored leg. Requires entry, side, yes_won."""
    won = side_won(leg.get("side"), leg.get("yes_won"))
    entry = clip_px(leg.get("entry"))
    out = dict(leg)
    out["won"] = won
    out["entry_capped"] = entry
    out["forecast"] = implied_forecast(entry, shift=shift) if entry is not None else None
    if won is None or entry is None:
        out["logloss_adv"] = None
        out["brier_skill"] = None
        return out
    out["logloss_adv"] = logloss_advantage(entry, won, shift=shift)
    out["brier_skill"] = brier_skill(entry, won, shift=shift)
    return out


def race_score(legs):
    """One stake-weighted score per race from that wallet's kept legs."""
    scored = [score_leg(l) for l in legs if l.get("logloss_adv") is not None
              or l.get("yes_won") is not None]
    scored = [score_leg(l) if "logloss_adv" not in l else l for l in scored]
    usable = [l for l in scored if l.get("logloss_adv") is not None]
    if not usable:
        return None
    w = sum(float(l.get("stake") or 0) for l in usable) or float(len(usable))
    def wavg(key):
        return sum(float(l.get(key) or 0) * float(l.get("stake") or 0) for l in usable) / w
    lead = max(usable, key=lambda l: float(l.get("stake") or 0))
    return {
        "race": lead.get("race") or lead.get("event"),
        "stake": sum(float(l.get("stake") or 0) for l in usable),
        "logloss_adv": wavg("logloss_adv"),
        "brier_skill": wavg("brier_skill"),
        "pnl": sum(float(l.get("pnl") or 0) for l in usable),
        "n_legs": len(usable),
        "lead": lead,
    }


def wallet_score(race_rows):
    """Stake-weighted mean of per-race scores."""
    usable = [r for r in race_rows if r and r.get("logloss_adv") is not None]
    if not usable:
        return None
    w = sum(float(r.get("stake") or 0) for r in usable) or float(len(usable))
    return {
        "n_races": len(usable),
        "stake": sum(float(r.get("stake") or 0) for r in usable),
        "logloss_adv": sum(r["logloss_adv"] * float(r.get("stake") or 0) for r in usable) / w,
        "brier_skill": sum(r["brier_skill"] * float(r.get("stake") or 0) for r in usable) / w,
        "pnl": sum(float(r.get("pnl") or 0) for r in usable),
    }


def clustered_ci(race_rows, key="logloss_adv", B=1500, seed=7, alpha=0.10):
    """Bootstrap CI clustered by race. race_rows have `race` and `key`."""
    groups = defaultdict(list)
    for r in race_rows:
        if r.get(key) is None:
            continue
        groups[r.get("race")].append(r)
    ids = list(groups)
    if not ids:
        return None, None, None
    def pooled(sample_ids):
        rows = [x for i in sample_ids for x in groups[i]]
        w = sum(float(x.get("stake") or 0) for x in rows) or float(len(rows))
        return sum(float(x[key]) * float(x.get("stake") or 0) for x in rows) / w
    point = pooled(ids)
    rng = random.Random(seed)
    draws = []
    for _ in range(B):
        sample = [ids[rng.randrange(len(ids))] for _ in ids]
        draws.append(pooled(sample))
    draws.sort()
    lo = draws[int((alpha / 2.0) * B)]
    hi = draws[min(B - 1, int((1.0 - alpha / 2.0) * B))]
    return point, lo, hi
