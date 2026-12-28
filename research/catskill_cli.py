#!/usr/bin/env python3
"""
Category-level wallet skill collector for non-sports markets.

    python3 research/catskill_cli.py --category ECONOMICS slate
    python3 research/catskill_cli.py --category POLITICS collect
    python3 research/catskill_cli.py --category FINANCE score
    python3 research/catskill_cli.py --category CRYPTO_DAILY slate   # refused

Reuses the EXP-038 scoring pattern: rebuild from v2 activity, drop two-sided
books, measure freshness from trades, score forecast-vs-entry log-loss/Brier
per category. Wallet-level output stays under ~/nl-research/<category>/.

Crypto dailies are unsupported (EXP-013 / PORTING-TO-OTHER-MARKETS.md).
"""
from __future__ import print_function

import argparse
import os
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from catskill import collect, skill, store
from catskill.categories import CategorySpec, crypto_daily_unsupported
from catskill.gamma import market_record
from catskill.http import STATS, reset_stats

MIN_STAKE = 2500.0


def cmd_slate(spec, args):
    reset_stats()
    dest = store.store_dir(spec.store, root=args.root)
    store.ensure_dir(dest)
    events, holes = collect.load_tag_events(spec.tags, include_open=True)
    if not events:
        if STATS["ok"] == 0:
            print("NETWORK FAILURE — no gamma events retrieved. This is not 'no markets'.")
            return 2
        print("No events for %s." % spec.name)
        return 0
    markets, skipped_daily, unresolved = [], [], []
    for e in events:
        if spec.dailies_unsupported and crypto_daily_unsupported(e):
            skipped_daily.append(e.get("slug"))
            continue
        for m in e.get("markets") or []:
            if m.get("closed") is False and not args.include_open:
                continue
            rec = market_record(e, m)
            rec["race"] = e.get("slug")
            rec["kind"] = spec.name
            rec["cutoff_ts"] = None
            if rec["yes_won"] is None:
                unresolved.append(rec)
            markets.append(rec)
    payload = {
        "built": datetime.now(timezone.utc).isoformat(),
        "category": spec.name,
        "n_events": len(events),
        "n_markets": len(markets),
        "n_unresolved": len(unresolved),
        "n_crypto_daily_skipped": len(skipped_daily),
        "crypto_daily_skipped": skipped_daily[:50],
        "holes": holes,
        "markets": markets,
        "unresolved": [{"event": u["event"], "condition_id": u["condition_id"],
                        "question": u["question"]} for u in unresolved],
    }
    store.write_json(os.path.join(dest, "slate.json"), payload)
    print("%s · %d events · %d markets · %d unresolved · %d crypto dailies skipped" %
          (spec.name, len(events), len(markets), len(unresolved), len(skipped_daily)))
    if skipped_daily:
        print("crypto dailies flagged unsupported (not scored): %d events" %
              len(skipped_daily))
    if holes:
        print("!! gamma holes: %s — slate is PARTIAL" % "; ".join(holes))
    return 0


def cmd_collect(spec, args):
    dest = store.store_dir(spec.store, root=args.root)
    slate = store.read_json(os.path.join(dest, "slate.json"))
    if not slate:
        print("no slate.json — run slate first")
        return 1
    markets = slate["markets"]
    trades_path = os.path.join(dest, "trades.jsonl")
    failed_m = collect.discover_wallets(markets, trades_path)
    wallets = collect.wallets_from_trades(trades_path)
    eligible = {w: meta for w, meta in wallets.items()
                if float(meta.get("usd") or 0) >= MIN_STAKE}
    store.write_json(os.path.join(dest, "wallets.json"),
                     {"n": len(eligible), "n_seen": len(wallets), "wallets": eligible})
    wallets = eligible
    conds = {m["condition_id"] for m in markets}
    failed_w = collect.pull_activity(list(wallets), os.path.join(dest, "activity"),
                                     conditions=conds)
    print("%s collect · %d/%d markets · %d wallets · %d activity fails" %
          (spec.name, len(markets) - len(failed_m), len(markets),
           len(wallets), len(failed_w)))
    if failed_m or failed_w:
        print("!! collection is PARTIAL")
    return 0


def cmd_score(spec, args):
    dest = store.store_dir(spec.store, root=args.root)
    slate = store.read_json(os.path.join(dest, "slate.json"))
    wallets = (store.read_json(os.path.join(dest, "wallets.json")) or {}).get("wallets") or {}
    if not slate or not wallets:
        print("need slate.json and wallets.json")
        return 1
    markets = {m["condition_id"]: m for m in slate["markets"]}
    scored, mm = [], 0
    now_ts = int(datetime.now(timezone.utc).timestamp())
    for w in wallets:
        path = os.path.join(dest, "activity", w + ".jsonl")
        rows = [r for r in store.read_jsonl(path) if not r.get("_empty")]
        legs = collect.legs_from_activity(rows, markets, now_ts, MIN_STAKE)
        result = collect.score_wallet(w, legs, min_stake=MIN_STAKE)
        if result["mm"]:
            mm += 1
        scored.append(result)
    race_rows = []
    for s in scored:
        if s.get("mm"):
            continue
        for r in s.get("races") or []:
            race_rows.append(r)
    point, lo, hi = skill.clustered_ci(race_rows)
    store.write_json(os.path.join(dest, "scores.json"), {
        "category": spec.name, "n_wallets": len(wallets), "n_mm": mm,
        "wallets": scored,
    })
    print("%s score · %d wallets · %d MM removed · %d race-rows" %
          (spec.name, len(wallets), mm, len(race_rows)))
    if point is not None:
        print("stake-weighted log-loss advantage %+.4f  race-clustered 90%% CI [%+.4f, %+.4f]"
              % (point, lo, hi))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description="Category-level wallet skill collector")
    p.add_argument("--category", required=True,
                   help="ECONOMICS | POLITICS | FINANCE | CRYPTO (CRYPTO_DAILY refused)")
    p.add_argument("cmd", choices=["slate", "collect", "score"])
    p.add_argument("--root", default=None)
    p.add_argument("--include-open", action="store_true")
    args = p.parse_args(argv)
    try:
        spec = CategorySpec.from_name(args.category)
    except ValueError as e:
        print(str(e))
        return 2
    return {"slate": cmd_slate, "collect": cmd_collect, "score": cmd_score}[args.cmd](spec, args)


if __name__ == "__main__":
    sys.exit(main())
