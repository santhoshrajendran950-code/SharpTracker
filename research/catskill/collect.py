"""Generic category collector: slate → trades → activity rebuild → skill.

Category-specific filters (which events count, when the cutoff is) are
injected by the caller. EXP-038 uses this with the midterm core slate.
"""
from __future__ import print_function

import os
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

from . import freshness, hedges, rebuild, skill, store, v2
from .categories import crypto_daily_unsupported
from .gamma import events_for_tag, market_record
from .http import STATS

CONCURRENCY = 2  # research default; data-api throttles hard


def load_tag_events(tags, include_open=True):
    events, holes = {}, []
    for tag in tags:
        closed_flags = (True, False) if include_open else (True,)
        for closed in closed_flags:
            rows, h = events_for_tag(tag, closed=closed)
            holes.extend(["%s closed=%s %s" % (tag, closed, x) for x in h])
            for e in rows:
                events.setdefault(e.get("slug"), e)
    return list(events.values()), holes


def discover_wallets(markets, trades_path, min_fill=0.0, concurrency=CONCURRENCY):
    """Walk /v2/trades per market. Resumable via trades_path jsonl."""
    done = store.done_keys(trades_path, "_condition_id")
    todo = [m for m in markets if m.get("condition_id") not in done]
    failed = []

    def one(m):
        rows, fail, trunc = v2.trades(condition=m["condition_id"], taker_only=False,
                                      start=1)
        return m, rows, fail, trunc

    n_ok = 0
    with ThreadPoolExecutor(concurrency) as ex:
        for m, rows, fail, trunc in ex.map(one, todo):
            if fail:
                failed.append(m["condition_id"])
                print("  trades FAIL %s" % m["condition_id"], file=sys.stderr)
                continue
            if not rows:
                store.append_jsonl(trades_path, {
                    "_condition_id": m["condition_id"], "_empty": True,
                    "_event": m.get("event"),
                })
            for r in rows:
                usd = v2.usdc_of(r)
                if usd < min_fill:
                    continue
                rec = dict(r)
                rec["_condition_id"] = m["condition_id"]
                rec["_event"] = m.get("event")
                rec["_truncated"] = trunc
                store.append_jsonl(trades_path, rec)
            n_ok += 1
            if n_ok % 25 == 0 or n_ok == len(todo):
                print("  trades: %d/%d markets" % (n_ok, len(todo)), flush=True)
    return failed


def wallets_from_trades(trades_path):
    wallets = {}
    for r in store.read_jsonl(trades_path):
        w = v2.wallet_of(r)
        if not w:
            continue
        x = wallets.setdefault(w, {"wallet": w, "name": r.get("name") or r.get("pseudonym") or "",
                                   "fills": 0, "usd": 0.0, "markets": set()})
        x["fills"] += 1
        x["usd"] += v2.usdc_of(r)
        if r.get("_condition_id"):
            x["markets"].add(r["_condition_id"])
    for x in wallets.values():
        x["markets"] = sorted(x["markets"])
        x["n_markets"] = len(x["markets"])
    return wallets


def pull_activity(wallets, activity_dir, conditions=None, concurrency=CONCURRENCY):
    """One activity file per wallet. Resumable."""
    store.ensure_dir(activity_dir)
    failed = []
    todo = []
    for w in wallets:
        path = os.path.join(activity_dir, w + ".jsonl")
        if os.path.exists(path):
            continue
        todo.append(w)

    def one(w):
        rows, fail, trunc = v2.activity(w, start=1)
        return w, rows, fail, trunc

    n = 0
    with ThreadPoolExecutor(concurrency) as ex:
        for w, rows, fail, trunc in ex.map(one, todo):
            n += 1
            path = os.path.join(activity_dir, w + ".jsonl")
            if fail:
                failed.append(w)
                print("  activity FAIL %s" % w, file=sys.stderr)
                continue
            keep = rows
            if conditions is not None:
                keep = [r for r in rows if v2.condition_of(r) in conditions
                        or (r.get("type") or "").upper() in
                        ("REWARD", "YIELD", "MAKER_REBATE", "TAKER_REBATE")]
            store.write_jsonl(path, keep or [{"_empty": True, "proxy_wallet": w}])
            if n % 25 == 0 or n == len(todo):
                print("  activity: %d/%d wallets" % (n, len(todo)), flush=True)
    return failed


def legs_from_activity(activity_rows, markets_by_cid, cutoff_ts, min_stake):
    """Rebuild legs at cutoff for one wallet."""
    if isinstance(markets_by_cid, dict):
        by_cid = markets_by_cid
        if by_cid and "condition_id" not in next(iter(by_cid.values())):
            by_cid = {m["condition_id"]: m for m in by_cid.values()}
    else:
        by_cid = {m["condition_id"]: m for m in markets_by_cid}
    state = rebuild.book_at(activity_rows, cutoff_ts=cutoff_ts)
    legs = []
    trades = [r for r in activity_rows if (r.get("type") or "TRADE").upper() == "TRADE"]
    for token, st in state.items():
        view = rebuild.position_view(st)
        if not view or view["stake"] < min_stake:
            continue
        m = by_cid.get(view["condition_id"])
        if not m:
            continue
        side = (view.get("outcome") or "").lower()
        if view["token_id"] and m.get("yes_token") and str(view["token_id"]) == str(m["yes_token"]):
            side = "yes"
        elif view["token_id"] and m.get("no_token") and str(view["token_id"]) == str(m["no_token"]):
            side = "no"
        fresh = freshness.measure(trades, view["token_id"], cutoff_ts, view["stake"])
        legs.append({
            "condition_id": view["condition_id"],
            "token_id": view["token_id"],
            "event": m.get("event"),
            "race": m.get("race") or m.get("event"),
            "title": m.get("title"),
            "question": m.get("question"),
            "outcome_name": m.get("outcome_name"),
            "side": side,
            "stake": view["stake"],
            "entry": view["entry"],
            "shares": view["shares"],
            "uncertain": view["uncertain"],
            "first_ts": view["first_ts"],
            "last_buy_ts": view["last_buy_ts"],
            "yes_won": m.get("yes_won"),
            "neg": m.get("neg"),
            "party": m.get("party"),
            "state": m.get("state"),
            "kind": m.get("kind"),
            "fresh": fresh,
        })
    return legs


def score_wallet(wallet, legs, min_stake=2500.0):
    """Hedge-resolve, drop undecided, score one race at a time."""
    if hedges.is_market_maker(legs):
        return {"wallet": wallet, "mm": True, "races": [], "score": None}
    by_event = defaultdict(list)
    for leg in legs:
        if float(leg.get("stake") or 0) < min_stake:
            continue
        by_event[leg.get("event")].append(leg)
    races = []
    for event, elgs in by_event.items():
        kept, flag = hedges.resolve_event(elgs, elgs[0].get("neg"))
        if flag == "HEDGE" or not kept:
            continue
        scored_legs = []
        for leg in kept:
            if leg.get("yes_won") is None:
                continue  # unresolved: left out, listed by the caller
            row = skill.score_leg(leg)
            row["hedge_flag"] = flag
            # P/L of this settled leg at $1 payout
            won = row.get("won")
            if won is True:
                row["pnl"] = float(leg["shares"]) - float(leg["stake"])
            elif won is False:
                row["pnl"] = -float(leg["stake"])
            else:
                row["pnl"] = 0.0
            scored_legs.append(row)
        rs = skill.race_score(scored_legs)
        if rs:
            rs["event"] = event
            rs["hedge_flag"] = flag
            rs["legs"] = scored_legs
            races.append(rs)
    return {"wallet": wallet, "mm": False, "races": races,
            "score": skill.wallet_score(races)}


def reported_pnl_for(wallet, conditions):
    """Sum of closed-position realized_pnl on the given conditions."""
    rows, fail, _ = v2.positions(wallet, status="CLOSED")
    if fail:
        return None
    total = 0.0
    want = set(conditions)
    for r in rows:
        cid = r.get("condition_id") or r.get("conditionId")
        if cid in want:
            total += v2.fnum(r.get("realized_pnl") if r.get("realized_pnl") is not None
                             else r.get("realizedPnl"))
    return total


def flag_crypto_dailies(events):
    return [e.get("slug") for e in events if crypto_daily_unsupported(e)]
