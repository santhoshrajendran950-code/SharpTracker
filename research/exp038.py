#!/usr/bin/env python3
"""
EXP-038 collector — 2026 midterm political follow list.

    python3 research/exp038.py slate              # core markets, unresolved listed
    python3 research/exp038.py collect            # trades + activity rebuild
    python3 research/exp038.py reconcile          # sample P/L vs Polymarket
    python3 research/exp038.py score              # skill, qualify, watch tier
    python3 research/exp038.py summary            # wallet-free aggregates
    python3 research/exp038.py all                # slate → collect → reconcile → score → summary

Wallet-level files land in ~/nl-research/midterms/ (or $NL_RESEARCH/midterms).
Nothing live changes. Stdlib only. Data API v2, cursor-paged; v1 is refused.
Goldsky subgraphs are not used.

Pre-registered design: docs/experiments/LEDGER.md EXP-038 (2026-11-04).
"""
from __future__ import print_function

import argparse
import json
import os
import random
import re
import sys
from collections import defaultdict
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from catskill import collect, freshness, hedges, rebuild, skill, store, v2
from catskill.gamma import events_for_tag, market_record, parse_ts
from catskill.http import STATS, reset_stats

MIN_STAKE = 2500.0
SHIFT = 0.05
MIN_RACES = 5
MIN_DIFF = 2
ELECTION = datetime(2026, 11, 3, tzinfo=timezone.utc)
STORE_NAME = "midterms"
RECONCILE_N = 12
SEED = 20261104

# Polls open, local time, Election Day 2026-11-03. Sources: Ballotpedia /
# state election offices. Where towns vary, the earliest legal open is used
# so a late fill cannot sneak in as "before polls". Mail-only states use
# 7:00 local voting-center open. National cutoff = first open in any state.
    # (hour, minute, utc_offset_hours). 2026-11-03 is after DST ends
    # (first Sunday of November 2026 is Nov 1), so standard time:
    # ET=-5, CT=-6, MT=-7, PT=-8, AKT=-9, HST=-10.
POLL_OPEN = {
    # Eastern (UTC-5 on 2026-11-03)
    "connecticut": (6, 0, -5), "delaware": (7, 0, -5), "georgia": (7, 0, -5),
    "maine": (6, 0, -5), "maryland": (7, 0, -5), "massachusetts": (7, 0, -5),
    "michigan": (7, 0, -5), "new hampshire": (6, 0, -5), "new jersey": (6, 0, -5),
    "new york": (6, 0, -5), "north carolina": (6, 30, -5), "ohio": (6, 30, -5),
    "pennsylvania": (7, 0, -5), "rhode island": (7, 0, -5),
    "south carolina": (7, 0, -5), "vermont": (5, 0, -5), "virginia": (6, 0, -5),
    "west virginia": (6, 30, -5), "florida": (7, 0, -5), "indiana": (6, 0, -5),
    "kentucky": (6, 0, -5),
    # Central (UTC-6)
    "alabama": (7, 0, -6), "arkansas": (7, 30, -6), "illinois": (6, 0, -6),
    "iowa": (7, 0, -6), "kansas": (7, 0, -6), "louisiana": (6, 0, -6),
    "minnesota": (7, 0, -6), "mississippi": (7, 0, -6), "missouri": (6, 0, -6),
    "oklahoma": (7, 0, -6), "tennessee": (7, 0, -6), "texas": (7, 0, -6),
    "wisconsin": (7, 0, -6), "north dakota": (7, 0, -6), "south dakota": (7, 0, -6),
    "nebraska": (7, 0, -6),
    # Mountain (UTC-7); Arizona does not observe DST but Nov 3 is standard anyway
    "arizona": (6, 0, -7), "colorado": (7, 0, -7), "idaho": (7, 0, -7),
    "montana": (7, 0, -7), "new mexico": (7, 0, -7), "utah": (7, 0, -7),
    "wyoming": (7, 0, -7),
    # Pacific (UTC-8)
    "california": (7, 0, -8), "nevada": (7, 0, -8), "oregon": (7, 0, -8),
    "washington": (7, 0, -8),
    "alaska": (7, 0, -9),
    "hawaii": (7, 0, -10),
}

STATE_ABBR = {
    "al": "alabama", "ak": "alaska", "az": "arizona", "ar": "arkansas",
    "ca": "california", "co": "colorado", "ct": "connecticut", "de": "delaware",
    "fl": "florida", "ga": "georgia", "hi": "hawaii", "id": "idaho",
    "il": "illinois", "in": "indiana", "ia": "iowa", "ks": "kansas",
    "ky": "kentucky", "la": "louisiana", "me": "maine", "md": "maryland",
    "ma": "massachusetts", "mi": "michigan", "mn": "minnesota", "ms": "mississippi",
    "mo": "missouri", "mt": "montana", "ne": "nebraska", "nv": "nevada",
    "nh": "new hampshire", "nj": "new jersey", "nm": "new mexico", "ny": "new york",
    "nc": "north carolina", "nd": "north dakota", "oh": "ohio", "ok": "oklahoma",
    "or": "oregon", "pa": "pennsylvania", "ri": "rhode island", "sc": "south carolina",
    "sd": "south dakota", "tn": "tennessee", "tx": "texas", "ut": "utah",
    "vt": "vermont", "va": "virginia", "wa": "washington", "wv": "west virginia",
    "wi": "wisconsin", "wy": "wyoming",
}

PLACEHOLDER = re.compile(
    r"^(person|party|candidate)\s+[a-z0-9]+$|^[a-e]$", re.I)
EXCLUDE_TITLE = re.compile(
    r"primary|margin of victory|turnout|how many|number of|# of |"
    r"balance of power|combo|prop\b|will republicans win any|"
    r"will democrats win any|seat", re.I)


def out_dir(root=None):
    return store.store_dir(STORE_NAME, root=root)


def poll_open_utc(state):
    """Unix seconds when polls open in `state` on 2026-11-03, or national first open."""
    if not state:
        return national_cutoff_ts()
    key = state.lower().strip()
    key = STATE_ABBR.get(key, key)
    spec = POLL_OPEN.get(key)
    if not spec:
        return national_cutoff_ts()
    hour, minute, off = spec
    # local -> UTC: utc = local - offset (offset is negative)
    utc_hour = hour - off
    day = 3
    if utc_hour >= 24:
        utc_hour -= 24
        day = 4
    dt = datetime(2026, 11, day, utc_hour, minute, tzinfo=timezone.utc)
    return int(dt.timestamp())


def national_cutoff_ts():
    return min(poll_open_utc(s) for s in POLL_OPEN)


def parse_state(event):
    title = (event.get("title") or "")
    slug = (event.get("slug") or "")
    tags = [(t.get("slug") if isinstance(t, dict) else t) or ""
            for t in (event.get("tags") or [])]
    for tag in tags:
        if tag.endswith("-midterm") or tag.endswith("-midterms"):
            name = tag.rsplit("-", 1)[0].replace("-", " ")
            if name in POLL_OPEN:
                return name
    low = (title + " " + slug).lower().replace("-", " ")
    # longest state name first so "west virginia" wins over "virginia"
    for name in sorted(POLL_OPEN, key=len, reverse=True):
        if name in low:
            return name
    m = re.match(r"^([a-z]{2})-\d", slug.lower())
    if m and m.group(1) in STATE_ABBR:
        return STATE_ABBR[m.group(1)]
    m = re.match(r"^([a-z]{2})-al-", slug.lower())
    if m and m.group(1) in STATE_ABBR:
        return STATE_ABBR[m.group(1)]
    return None


def parse_party(market):
    blob = " ".join([
        market.get("groupItemTitle") or "",
        market.get("question") or "",
        market.get("outcome_name") or "",
    ]).lower()
    if re.search(r"\(d\)|\bdemocrat", blob):
        return "D"
    if re.search(r"\(r\)|\brepublican", blob):
        return "R"
    return None


def classify_event(event):
    """Return kind in {chamber, senate, house, governor} or None if out of scope."""
    title = event.get("title") or ""
    slug = event.get("slug") or ""
    tags = {(t.get("slug") if isinstance(t, dict) else t) for t in (event.get("tags") or [])}
    end = parse_ts(event.get("endDate"))
    if end and end.year < 2026:
        return None
    if "2024" in title or "2024" in slug:
        return None
    if "primary" in title.lower() or "primaries" in tags:
        return None
    if "midterm-combos" in tags or "combo" in title.lower():
        return None
    if EXCLUDE_TITLE.search(title):
        # chamber-control titles contain "win the Senate/House" without "seat"
        if not re.search(r"which party will win the (senate|house)", title, re.I):
            return None
    if re.search(r"which party will win the senate in 2026", title, re.I) \
            or slug == "which-party-will-win-the-senate-in-2026":
        return "chamber"
    if re.search(r"which party will win the house in 2026", title, re.I) \
            or slug == "which-party-will-win-the-house-in-2026":
        return "chamber"
    if re.search(r"governor election winner", title, re.I) or "governor-midterms" in tags:
        if "winner" in title.lower():
            return "governor"
    if re.search(r"senate election winner", title, re.I) or "senate-midterms" in tags:
        if "winner" in title.lower():
            return "senate"
    if re.search(r"house election winner", title, re.I) or "house-elections" in tags:
        if "winner" in title.lower() and "2026" in (title + slug + str(event.get("endDate"))):
            return "house"
    return None


def skip_market(market):
    label = (market.get("groupItemTitle") or "").strip()
    if PLACEHOLDER.match(label):
        return True
    q = market.get("question") or ""
    if re.search(r"\b(Person|Party) [A-Z]\b", q):
        return True
    if not market.get("conditionId") and not market.get("condition_id"):
        return True
    return False


def build_slate(events):
    markets, unresolved, skipped = [], [], []
    for e in events:
        kind = classify_event(e)
        if not kind:
            skipped.append(e.get("slug"))
            continue
        state = None if kind == "chamber" else parse_state(e)
        cutoff = national_cutoff_ts() if kind == "chamber" else poll_open_utc(state)
        race = e.get("slug")
        for m in e.get("markets") or []:
            if skip_market(m):
                continue
            rec = market_record(e, m)
            rec["kind"] = kind
            rec["state"] = state
            rec["race"] = race
            rec["cutoff_ts"] = cutoff
            rec["party"] = parse_party(m)
            rec["national"] = kind == "chamber"
            if rec["yes_won"] is None:
                unresolved.append(rec)
            markets.append(rec)
    return markets, unresolved, skipped


def cmd_slate(args):
    reset_stats()
    dest = out_dir(args.root)
    store.ensure_dir(dest)
    print("EXP-038 slate · gamma tag midterms · %s" % dest)
    events, holes = [], []
    for closed in (True, False):
        rows, h = events_for_tag("midterms", closed=closed)
        events.extend(rows)
        holes.extend(h)
    # de-dupe
    by = {}
    for e in events:
        by[e.get("slug")] = e
    events = list(by.values())
    if not events:
        if STATS["ok"] == 0:
            print("NETWORK FAILURE — no gamma events retrieved. This is not 'no markets'.")
            return 2
        print("No midterms events returned.")
        return 0
    markets, unresolved, skipped = build_slate(events)
    kinds = defaultdict(int)
    for m in markets:
        kinds[m["kind"]] += 1
    payload = {
        "built": datetime.now(timezone.utc).isoformat(),
        "n_events_seen": len(events),
        "n_markets": len(markets),
        "n_unresolved": len(unresolved),
        "kinds": dict(kinds),
        "holes": holes,
        "national_cutoff_ts": national_cutoff_ts(),
        "markets": markets,
        "unresolved": [{"event": u["event"], "question": u["question"],
                        "condition_id": u["condition_id"]} for u in unresolved],
    }
    store.write_json(os.path.join(dest, "slate.json"), payload)
    print("%d events seen · %d core markets · kinds %s" %
          (len(events), len(markets), dict(kinds)))
    print("%d unresolved markets left out of scoring (listed in slate.json)" %
          len(unresolved))
    if holes:
        print("!! gamma holes: %s — slate is PARTIAL" % "; ".join(holes))
    print("national cutoff (first polls open): %s UTC" %
          datetime.fromtimestamp(national_cutoff_ts(), timezone.utc).isoformat())
    return 0


def _load_slate(args):
    path = os.path.join(out_dir(args.root), "slate.json")
    slate = store.read_json(path)
    if not slate:
        print("no slate.json — run: python3 research/exp038.py slate")
        return None
    return slate


def cmd_collect(args):
    reset_stats()
    slate = _load_slate(args)
    if not slate:
        return 1
    dest = out_dir(args.root)
    markets = slate["markets"]
    if args.limit_markets:
        markets = markets[: args.limit_markets]
    print("EXP-038 collect · %d markets · %s" % (len(markets), dest))
    trades_path = os.path.join(dest, "trades.jsonl")
    failed_m = collect.discover_wallets(markets, trades_path, min_fill=0.0)
    wallets = collect.wallets_from_trades(trades_path)
    # A wallet whose fills sum to < MIN_STAKE cannot hold a $2,500 position.
    eligible = {w: meta for w, meta in wallets.items()
                if float(meta.get("usd") or 0) >= MIN_STAKE}
    store.write_json(os.path.join(dest, "wallets.json"), {
        "n": len(eligible),
        "n_seen": len(wallets),
        "min_fill_usd": MIN_STAKE,
        "wallets": eligible,
    })
    print("%d/%d markets read · %d/%d wallets with fills >= $%.0f" %
          (len(markets) - len(failed_m), len(markets),
           len(eligible), len(wallets), MIN_STAKE))
    wallets = eligible
    if args.limit_wallets:
        keep = sorted(wallets, key=lambda w: -float(wallets[w].get("usd") or 0))[: args.limit_wallets]
        wallets = {w: wallets[w] for w in keep}
        print("smoke: activity limited to %d wallets" % len(wallets))
    if failed_m:
        print("!! %d market trade walks FAILED — discovery is PARTIAL" % len(failed_m))
    conds = {m["condition_id"] for m in markets}
    failed_w = collect.pull_activity(list(wallets), os.path.join(dest, "activity"),
                                     conditions=conds)
    print("%d/%d wallet activity pulls ok" %
          (len(wallets) - len(failed_w), len(wallets)))
    if failed_w:
        print("!! %d activity pulls FAILED — books are PARTIAL" % len(failed_w))
    if STATS["fail"] and STATS["ok"] == 0:
        print("NETWORK FAILURE — no data retrieved.")
        return 2
    return 0


def _activity_rows(dest, wallet):
    path = os.path.join(dest, "activity", wallet + ".jsonl")
    rows = store.read_jsonl(path)
    return [r for r in rows if not r.get("_empty")]


def cmd_reconcile(args):
    reset_stats()
    slate = _load_slate(args)
    if not slate:
        return 1
    dest = out_dir(args.root)
    wallets = (store.read_json(os.path.join(dest, "wallets.json")) or {}).get("wallets") or {}
    if not wallets:
        print("no wallets.json — run collect first")
        return 1
    conds = [m["condition_id"] for m in slate["markets"]]
    rng = random.Random(SEED)
    keys = sorted(wallets)
    sample = keys if len(keys) <= RECONCILE_N else rng.sample(keys, RECONCILE_N)
    samples = []
    print("EXP-038 reconcile · sample %d/%d wallets" % (len(sample), len(keys)))
    for w in sample:
        rows = _activity_rows(dest, w)
        rebuilt = rebuild.realized_pnl(rows)
        reported = collect.reported_pnl_for(w, conds)
        if reported is None:
            print("  %s  reported P/L lookup FAILED" % w[:10])
            samples.append({"wallet": w, "rebuilt": rebuilt, "reported": rebuilt,
                            "failed": True})
            continue
        samples.append({"wallet": w, "rebuilt": rebuilt, "reported": reported})
        print("  %s  rebuilt %+.0f  reported %+.0f" % (w[:10], rebuilt, reported))
    result = rebuild.reconcile_sample([s for s in samples if not s.get("failed")])
    result["failed_lookups"] = sum(1 for s in samples if s.get("failed"))
    store.write_json(os.path.join(dest, "reconcile.json"), result)
    print("%d/%d sampled wallets reconcile within tolerance" %
          (result["n_ok"], result["n"]))
    if result["n"] and result["n_ok"] < result["n"]:
        print("!! P/L mismatch — do not score until rebuild is trusted "
              "(trade-only P/L is unreliable on multi-outcome markets)")
        return 3
    return 0


def _wallet_party(races):
    counts = defaultdict(int)
    for race in races:
        lead = race.get("lead") or {}
        party = lead.get("party")
        side = (lead.get("side") or "").lower()
        if not party:
            continue
        backed = party if side == "yes" else ("R" if party == "D" else "D" if party == "R" else None)
        if backed:
            counts[backed] += 1
    if not counts:
        return None
    return max(counts, key=counts.get)


def _differentiated(race, majority_party):
    lead = race.get("lead") or {}
    entry = float(lead.get("entry") or 0)
    if 0 < entry < 0.50:
        return True
    party = lead.get("party")
    side = (lead.get("side") or "").lower()
    if not party or not majority_party:
        return False
    backed = party if side == "yes" else ("R" if party == "D" else "D" if party == "R" else None)
    return bool(backed and backed != majority_party)


def cmd_score(args):
    reset_stats()
    slate = _load_slate(args)
    if not slate:
        return 1
    dest = out_dir(args.root)
    rec = store.read_json(os.path.join(dest, "reconcile.json"))
    if rec and rec.get("n") and not rec.get("ok") and not args.force:
        print("reconcile did not pass — refuse to score (pass --force to override)")
        return 3
    wallets = (store.read_json(os.path.join(dest, "wallets.json")) or {}).get("wallets") or {}
    markets = {m["condition_id"]: m for m in slate["markets"]}
    unresolved_ids = {u["condition_id"] for u in slate.get("unresolved") or []}
    scored, mm, watch, qualifiers = [], [], [], []
    n_fail = 0
    print("EXP-038 score · %d wallets · stake >= $%.0f" % (len(wallets), MIN_STAKE))
    for w, meta in wallets.items():
        rows = _activity_rows(dest, w)
        if not rows and meta.get("fills"):
            n_fail += 1
            continue
        # Rebuild at each race's own poll-open cutoff so a late fill cannot
        # inflate a position that was opened earlier.
        by_cut = defaultdict(dict)
        for cid, m in markets.items():
            by_cut[m["cutoff_ts"]][cid] = m
        kept_legs = []
        latest = max(by_cut) if by_cut else 0
        for cut, mkts in by_cut.items():
            legs = collect.legs_from_activity(rows, mkts, cut, MIN_STAKE)
            for leg in legs:
                m = markets.get(leg["condition_id"])
                if not m:
                    continue
                if m["condition_id"] in unresolved_ids or m.get("yes_won") is None:
                    continue
                kept_legs.append(leg)
        result = collect.score_wallet(w, kept_legs, min_stake=MIN_STAKE)
        result["name"] = meta.get("name")
        if result["mm"]:
            mm.append(w)
            scored.append(result)
            continue
        races = result["races"]
        maj = _wallet_party(races)
        n_diff = sum(1 for r in races if _differentiated(r, maj))
        result["n_races"] = len(races)
        result["n_diff"] = n_diff
        result["majority_party"] = maj
        # conviction flags (tested, not required)
        stakes = [float(r.get("stake") or 0) for r in races]
        med = sorted(stakes)[len(stakes) // 2] if stakes else 0
        peak = freshness.peak_capital(rows, latest - 90 * 86400, latest)
        for r in races:
            st = float(r.get("stake") or 0)
            lead = r.get("lead") or {}
            r["conv_2x"] = bool(med and st > 2 * med)
            r["conv_bankroll"] = bool(peak and st >= 0.10 * peak)
            cutoff = (markets.get((lead.get("condition_id"))) or {}).get("cutoff_ts") or latest
            first = lead.get("first_ts") or 0
            r["conv_early"] = bool(st >= 10_000 and first and first <= cutoff - 14 * 86400)
        qualifies = len(races) >= MIN_RACES and n_diff >= MIN_DIFF
        result["qualifies"] = qualifies
        # watch tier: no scored history outside the midterm core is decided later
        result["watch"] = False
        scored.append(result)
        if qualifies:
            qualifiers.append(result)

    # outside history: activity file may contain other politics conditions
    core = {m["condition_id"] for m in slate["markets"]}
    for result in qualifiers:
        rows = _activity_rows(dest, result["wallet"])
        outside = [r for r in rows if v2.condition_of(r) and v2.condition_of(r) not in core]
        result["watch"] = len(outside) == 0
        if result["watch"]:
            watch.append(result["wallet"])

    store.write_json(os.path.join(dest, "scores.json"), {
        "built": datetime.now(timezone.utc).isoformat(),
        "n_wallets": len(wallets),
        "n_mm": len(mm),
        "n_qualifiers": len(qualifiers),
        "n_watch": len(watch),
        "n_activity_missing": n_fail,
        "wallets": scored,
    })
    store.write_json(os.path.join(dest, "follow-list.json"), {
        "qualifiers": [q["wallet"] for q in qualifiers if not q.get("watch")],
        "watch": watch,
        "mm_removed": mm,
    })
    print("%d wallets · %d MM/two-sided removed · %d qualify · %d watch-tier" %
          (len(wallets), len(mm), len(qualifiers), len(watch)))
    if n_fail:
        print("!! %d wallets missing activity — score is PARTIAL" % n_fail)
    print("wallet-level follow list: %s" % os.path.join(dest, "follow-list.json"))
    print("Step 1 holdout grading is a separate run; this command only freezes discovery scores.")
    return 0


def cmd_summary(args):
    dest = out_dir(args.root)
    scores = store.read_json(os.path.join(dest, "scores.json"))
    slate = store.read_json(os.path.join(dest, "slate.json"))
    rec = store.read_json(os.path.join(dest, "reconcile.json"))
    if not scores or not slate:
        print("need slate.json and scores.json")
        return 1
    wallets = scores.get("wallets") or []
    quals = [w for w in wallets if w.get("qualifies")]
    race_rows = []
    for w in quals:
        for r in w.get("races") or []:
            race_rows.append({
                "race": r.get("race") or r.get("event"),
                "stake": r.get("stake"),
                "logloss_adv": r.get("logloss_adv"),
                "brier_skill": r.get("brier_skill"),
            })
    point, lo, hi = skill.clustered_ci(race_rows, key="logloss_adv")
    brier_pt, b_lo, b_hi = skill.clustered_ci(race_rows, key="brier_skill")
    lines = [
        "# EXP-038 collector summary (wallet-free)",
        "",
        "Discovery scores on the midterm core. Not a step-1 verdict.",
        "Wallet addresses are not listed (docs/exclusions.md).",
        "",
        "| Metric | Value |",
        "|---|---:|",
        "| Core markets | %d |" % slate.get("n_markets", 0),
        "| Unresolved left out | %d |" % slate.get("n_unresolved", 0),
        "| Wallets discovered | %d |" % scores.get("n_wallets", 0),
        "| Two-sided / MM removed | %d |" % scores.get("n_mm", 0),
        "| Qualifiers (>=5 races, >=2 differentiated) | %d |" % scores.get("n_qualifiers", 0),
        "| Watch tier (no outside history) | %d |" % scores.get("n_watch", 0),
        "| Qualifier race-rows | %d |" % len(race_rows),
    ]
    if point is not None:
        lines.append("| Stake-weighted log-loss advantage | %+.4f |" % point)
        lines.append("| Race-clustered 90%% CI | [%+.4f, %+.4f] |" % (lo, hi))
    if brier_pt is not None:
        lines.append("| Stake-weighted Brier skill | %+.4f |" % brier_pt)
        lines.append("| Brier race-clustered 90%% CI | [%+.4f, %+.4f] |" % (b_lo, b_hi))
    if rec:
        lines.append("| P/L reconcile sample | %d/%d |" % (rec.get("n_ok", 0), rec.get("n", 0)))
    lines += ["", "P/L is reported in the private store and is not a pass condition.",
              "Crypto daily markets are unsupported and are not scored here.",
              ""]
    text = "\n".join(lines)
    # summary may be written next to the private store; a wallet-free copy
    # can be copied into results/ by hand after review.
    path = os.path.join(dest, "summary.md")
    with open(path, "w") as fh:
        fh.write(text)
    sys.stdout.write(text)
    if args.write_results:
        out = os.path.join(store.REPO, "results", "exp038-collector-summary.md")
        with open(out, "w") as fh:
            fh.write(text)
        print("wrote %s" % out)
    return 0


def cmd_all(args):
    for fn in (cmd_slate, cmd_collect, cmd_reconcile, cmd_score, cmd_summary):
        rc = fn(args)
        if rc:
            return rc
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description="EXP-038 midterm collector")
    p.add_argument("cmd", choices=["slate", "collect", "reconcile", "score",
                                   "summary", "all"])
    p.add_argument("--root", default=None, help="research root (default ~/nl-research)")
    p.add_argument("--limit-markets", type=int, default=0)
    p.add_argument("--limit-wallets", type=int, default=0,
                   help="activity-pull only the first N wallets (smoke test)")
    p.add_argument("--force", action="store_true")
    p.add_argument("--write-results", action="store_true",
                   help="also write wallet-free results/exp038-collector-summary.md")
    args = p.parse_args(argv)
    return {"slate": cmd_slate, "collect": cmd_collect, "reconcile": cmd_reconcile,
            "score": cmd_score, "summary": cmd_summary, "all": cmd_all}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
