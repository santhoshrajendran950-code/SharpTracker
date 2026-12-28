"""Rebuild a wallet's book from activity: trades plus splits/merges/conversions.

Trade-only P/L is unreliable on multi-outcome markets (EXP-038). Same share
accounting as research/lib/bt_rebuild.py, with REDEEM applied after the
cutoff so realised P/L can be reconciled to Polymarket's reported figure.

    TRADE BUY    shares += size, cost += usdc
    TRADE SELL   shares -= size, cost reduced pro-rata
    SPLIT        shares += size on the touched token (basis uncertain)
    MERGE        shares -= size (basis uncertain)
    CONVERSION   shares -= size (neg-risk; basis uncertain)
    REDEEM       post-settlement cash in; ignored for the pre-cutoff book
"""
from __future__ import print_function

from collections import defaultdict

from .v2 import condition_of, fnum, token_of, ts_of, usdc_of

SHARE_TYPES = {"TRADE", "SPLIT", "MERGE", "CONVERSION"}
CASH_TYPES = {"TRADE", "SPLIT", "MERGE", "CONVERSION", "REDEEM"}
IGNORE_TYPES = {"MAKER_REBATE", "TAKER_REBATE", "YIELD", "REWARD",
                "REFERRAL_REWARD", "DEPOSIT", "WITHDRAWAL"}


def _new():
    return {"shares": 0.0, "cost": 0.0, "buy_sh": 0.0, "buy_cost": 0.0,
            "sell_usdc": 0.0, "redeem_usdc": 0.0, "uncertain": False,
            "neg": False, "n": 0, "first_ts": None, "last_buy_ts": None,
            "condition_id": None, "outcome": None, "token_id": None}


def apply_row(state, row, cutoff_ts=None):
    """Apply one activity row. Rows after cutoff_ts do not change the book
    used for scoring, but REDEEM after cutoff still counts toward P/L."""
    typ = (row.get("type") or "TRADE").upper()
    if typ in IGNORE_TYPES:
        return
    ts = ts_of(row)
    token = token_of(row)
    if not token:
        return
    s = state[token]
    s["token_id"] = token
    s["condition_id"] = condition_of(row) or s["condition_id"]
    s["outcome"] = row.get("outcome") or s["outcome"]
    size = fnum(row.get("size"))
    usdc = usdc_of(row)
    after = cutoff_ts is not None and ts > cutoff_ts

    if typ == "REDEEM":
        s["redeem_usdc"] += usdc
        return
    if after:
        return
    if typ not in SHARE_TYPES:
        return

    s["n"] += 1
    if s["first_ts"] is None or ts < s["first_ts"]:
        s["first_ts"] = ts

    if typ == "TRADE":
        side = (row.get("side") or "").upper()
        if side == "BUY":
            s["shares"] += size
            s["cost"] += usdc
            s["buy_sh"] += size
            s["buy_cost"] += usdc
            s["last_buy_ts"] = ts if s["last_buy_ts"] is None else max(s["last_buy_ts"], ts)
        else:
            if s["shares"] <= 0:
                s["neg"] = True
                return
            cut = min(size, s["shares"])
            s["cost"] -= s["cost"] * (cut / s["shares"])
            s["shares"] -= cut
            s["sell_usdc"] += usdc
            if size > cut + 1e-9:
                s["neg"] = True
    elif typ == "SPLIT":
        s["shares"] += size
        s["cost"] += usdc / 2.0 if usdc else 0.0  # USDC mints both sides
        s["uncertain"] = True
    else:  # MERGE / CONVERSION
        if s["shares"] <= 0:
            s["neg"] = True
            return
        cut = min(size, s["shares"])
        s["cost"] -= s["cost"] * (cut / s["shares"])
        s["shares"] -= cut
        s["uncertain"] = True
        if size > cut + 1e-9:
            s["neg"] = True


def book_at(rows, cutoff_ts=None):
    """token_id -> position state after applying rows in time order."""
    state = defaultdict(_new)
    for row in sorted(rows, key=ts_of):
        apply_row(state, row, cutoff_ts=cutoff_ts)
    return state


def position_view(state_row, min_shares=1e-6):
    """Stake / entry for a live reconstructed leg, or None if flat/truncated."""
    s = state_row
    if s["neg"] or s["shares"] < min_shares:
        return None
    stake = s["cost"]
    entry = (s["cost"] / s["shares"]) if s["shares"] else 0.0
    return {
        "shares": s["shares"],
        "stake": stake,
        "entry": entry,
        "buy_cost": s["buy_cost"],
        "uncertain": s["uncertain"],
        "first_ts": s["first_ts"],
        "last_buy_ts": s["last_buy_ts"],
        "condition_id": s["condition_id"],
        "outcome": s["outcome"],
        "token_id": s["token_id"],
    }


def realized_pnl(rows):
    """Cash P/L from activity on the pulled markets.

    BUY/SPLIT spend USDC; SELL/MERGE/REDEEM return it. CONVERSION is treated
    as a share move with no extra cash (the USDC leg is not attributable).
    """
    pnl = 0.0
    for row in rows:
        typ = (row.get("type") or "TRADE").upper()
        usdc = usdc_of(row)
        if typ == "TRADE":
            pnl += usdc if (row.get("side") or "").upper() == "SELL" else -usdc
        elif typ == "REDEEM":
            pnl += usdc
        elif typ == "MERGE":
            pnl += usdc
        elif typ == "SPLIT":
            pnl -= usdc
    return pnl


def reconcile_sample(samples, tol=0.15):
    """Compare reconstructed P/L to Polymarket reported P/L.

    samples: iterable of {wallet, rebuilt, reported}. A wallet agrees when
    the absolute gap is <= $1 or the relative gap is <= tol.
    """
    rows, n_ok = [], 0
    for s in samples:
        rebuilt, reported = float(s["rebuilt"]), float(s["reported"])
        gap = rebuilt - reported
        denom = max(abs(reported), 1.0)
        ok = abs(gap) <= 1.0 or abs(gap) / denom <= tol
        n_ok += int(ok)
        rows.append({"wallet": s.get("wallet"), "rebuilt": rebuilt,
                     "reported": reported, "gap": gap, "ok": ok})
    n = len(rows)
    return {"n": n, "n_ok": n_ok, "ok": n > 0 and n_ok == n, "rows": rows}
