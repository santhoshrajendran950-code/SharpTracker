"""python3 -m unittest tests/test_exp038.py  (needs no network)"""
from __future__ import print_function

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "research"))

import exp038
from catskill import http, store


def _event(slug, title, tags, markets, end="2026-11-04T04:59:00Z", neg=True):
    return {
        "slug": slug, "title": title, "endDate": end, "negRisk": neg,
        "closed": True, "id": slug,
        "tags": [{"slug": t} for t in tags],
        "markets": markets,
    }


def _mkt(cid, question, group, yes_won=True, closed=True):
    px = '["1", "0"]' if yes_won else '["0", "1"]'
    if not closed:
        px = '["0.55", "0.45"]'
    return {
        "conditionId": cid, "question": question, "groupItemTitle": group,
        "closed": closed, "outcomePrices": px, "outcomes": '["Yes", "No"]',
        "clobTokenIds": '["%s-yes", "%s-no"]' % (cid, cid),
        "volumeNum": 100000,
    }


class Classify(unittest.TestCase):
    def test_core_kinds(self):
        self.assertEqual(exp038.classify_event(_event(
            "which-party-will-win-the-senate-in-2026",
            "Which party will win the Senate in 2026?",
            ["midterms"], [])), "chamber")
        self.assertEqual(exp038.classify_event(_event(
            "georgia-senate-election-winner",
            "Georgia Senate Election Winner",
            ["senate-midterms", "georgia-midterm", "midterms"], [])), "senate")
        self.assertEqual(exp038.classify_event(_event(
            "ca-51-house-election-winner",
            "CA-51 House Election Winner",
            ["house-elections", "midterms"], [])), "house")
        self.assertEqual(exp038.classify_event(_event(
            "arizona-governor-winner-2026",
            "Arizona Governor Election Winner",
            ["governor-midterms", "arizona-midterm"], [])), "governor")

    def test_excludes_primary_combo_2024_seats(self):
        self.assertIsNone(exp038.classify_event(_event(
            "california-governor-primary-election-margin-of-victory",
            "California Governor Primary Election: Margin of Victory?",
            ["primaries", "margin"], [], end="2026-06-02T00:00:00Z")))
        self.assertIsNone(exp038.classify_event(_event(
            "balance-of-power-2026-midterms",
            "Balance of Power: 2026 Midterms",
            ["midterms", "midterm-combos"], [])))
        self.assertIsNone(exp038.classify_event(_event(
            "of-republican-senate-seats-after-election",
            "# of Republican Senate seats after Election?",
            ["midterms"], [], end="2024-11-05T12:00:00Z")))

    def test_placeholder_markets_skipped(self):
        self.assertTrue(exp038.skip_market(_mkt("c", "Will Person A win?", "Person A")))
        self.assertFalse(exp038.skip_market(
            _mkt("c", "Will the Democrats win the Georgia Senate race in 2026?",
                 "Jon Ossoff (D)")))

    def test_party_parse(self):
        self.assertEqual(exp038.parse_party(
            {"groupItemTitle": "Jon Ossoff (D)", "question": ""}), "D")
        self.assertEqual(exp038.parse_party(
            {"groupItemTitle": "Sara Jacobs (D)",
             "question": "Will the Democratic Party win the CA-51 House seat?"}), "D")


class Cutoffs(unittest.TestCase):
    def test_vermont_is_first_open(self):
        vt = exp038.poll_open_utc("vermont")
        ga = exp038.poll_open_utc("georgia")
        hi = exp038.poll_open_utc("hawaii")
        nat = exp038.national_cutoff_ts()
        self.assertEqual(nat, vt)
        self.assertLess(vt, ga)
        self.assertLess(ga, hi)
        # Vermont 5:00 ET on 2026-11-03 = 10:00 UTC
        self.assertEqual(
            datetime.fromtimestamp(vt, timezone.utc),
            datetime(2026, 11, 3, 10, 0, tzinfo=timezone.utc))

    def test_chamber_uses_national_cutoff(self):
        ev = _event("which-party-will-win-the-house-in-2026",
                    "Which party will win the House in 2026?",
                    ["midterms"],
                    [_mkt("0xhouse", "Will the Democratic Party control the House after the 2026 Midterm elections?",
                          "Democratic Party")])
        markets, unresolved, _ = exp038.build_slate([ev])
        self.assertEqual(len(markets), 1)
        self.assertEqual(markets[0]["cutoff_ts"], exp038.national_cutoff_ts())
        self.assertEqual(unresolved, [])


class Pipeline(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="exp038-")
        self.wallet_sharp = "0x1111111111111111111111111111111111111111"
        self.wallet_mm = "0x2222222222222222222222222222222222222222"
        self.wallet_late = "0x3333333333333333333333333333333333333333"
        # Five resolved Senate races, all YES on the Democrat at 0.40, all won.
        self.races = []
        markets = []
        for i, st in enumerate(["georgia", "arizona", "nevada", "pennsylvania", "wisconsin"]):
            slug = "%s-senate-election-winner" % st
            cid = "0x%02d" % i
            ev = _event(slug, "%s Senate Election Winner" % st.title(),
                        ["senate-midterms", "%s-midterm" % st, "midterms"],
                        [_mkt(cid, "Will the Democrats win the %s Senate race in 2026?" % st.title(),
                              "Democrat (D)", yes_won=True)])
            self.races.append(ev)
            markets.append(ev["markets"][0])
        self.events = self.races
        self.cutoff = exp038.poll_open_utc("georgia")

        def fake(url):
            if "gamma-api.polymarket.com/events" in url:
                closed = "closed=true" in url
                if "closed=false" in url:
                    return []
                if "offset=0" in url or "offset=" not in url:
                    return self.events if closed or "closed=" not in url else []
                return []
            if "/v2/trades" in url:
                cid = None
                if "condition=" in url:
                    cid = url.split("condition=")[1].split("&")[0]
                rows = []
                for ev in self.events:
                    m = ev["markets"][0]
                    if cid and m["conditionId"] != cid:
                        continue
                    token = m["conditionId"] + "-yes"
                    # sharp: $4,000 at 0.40 before cutoff
                    rows.append({
                        "proxy_wallet": self.wallet_sharp, "condition_id": m["conditionId"],
                        "token_id": token, "side": "BUY", "size": 10000, "price": 0.40,
                        "usdc_size": 4000, "timestamp": self.cutoff - 86400,
                        "outcome": "Yes", "name": "sharp",
                    })
                    # MM buys both sides
                    rows.append({
                        "proxy_wallet": self.wallet_mm, "condition_id": m["conditionId"],
                        "token_id": token, "side": "BUY", "size": 10000, "price": 0.40,
                        "usdc_size": 4000, "timestamp": self.cutoff - 86400,
                        "outcome": "Yes",
                    })
                    rows.append({
                        "proxy_wallet": self.wallet_mm, "condition_id": m["conditionId"],
                        "token_id": m["conditionId"] + "-no", "side": "BUY",
                        "size": 10000, "price": 0.60, "usdc_size": 6000,
                        "timestamp": self.cutoff - 86400, "outcome": "No",
                    })
                    # late wallet buys after polls open
                    rows.append({
                        "proxy_wallet": self.wallet_late, "condition_id": m["conditionId"],
                        "token_id": token, "side": "BUY", "size": 10000, "price": 0.40,
                        "usdc_size": 4000,
                        "timestamp": exp038.poll_open_utc(st) + 3600,
                        "outcome": "Yes",
                    })
                return {"data": rows, "pagination": {"next_cursor": None, "has_more": False}}
            if "/v2/activity" in url:
                user = url.split("user=")[1].split("&")[0]
                rows = []
                for ev in self.events:
                    m = ev["markets"][0]
                    token_yes = m["conditionId"] + "-yes"
                    token_no = m["conditionId"] + "-no"
                    if user == self.wallet_sharp:
                        rows.append({
                            "type": "TRADE", "proxy_wallet": user,
                            "condition_id": m["conditionId"], "token_id": token_yes,
                            "side": "BUY", "size": 10000, "price": 0.40, "usdc_size": 4000,
                            "timestamp": self.cutoff - 86400, "outcome": "Yes",
                        })
                        rows.append({
                            "type": "REDEEM", "proxy_wallet": user,
                            "condition_id": m["conditionId"], "token_id": token_yes,
                            "size": 10000, "usdc_size": 10000,
                            "timestamp": self.cutoff + 10 * 86400, "outcome": "Yes",
                        })
                    elif user == self.wallet_mm:
                        rows.append({
                            "type": "TRADE", "proxy_wallet": user,
                            "condition_id": m["conditionId"], "token_id": token_yes,
                            "side": "BUY", "size": 10000, "price": 0.40, "usdc_size": 4000,
                            "timestamp": self.cutoff - 86400, "outcome": "Yes",
                        })
                        rows.append({
                            "type": "TRADE", "proxy_wallet": user,
                            "condition_id": m["conditionId"], "token_id": token_no,
                            "side": "BUY", "size": 10000, "price": 0.60, "usdc_size": 6000,
                            "timestamp": self.cutoff - 86400, "outcome": "No",
                        })
                    elif user == self.wallet_late:
                        rows.append({
                            "type": "TRADE", "proxy_wallet": user,
                            "condition_id": m["conditionId"], "token_id": token_yes,
                            "side": "BUY", "size": 10000, "price": 0.40, "usdc_size": 4000,
                            "timestamp": exp038.poll_open_utc(
                                ev["slug"].split("-")[0]) + 3600,
                            "outcome": "Yes",
                        })
                return {"data": rows, "pagination": {"next_cursor": None, "has_more": False}}
            if "/v2/positions" in url:
                user = url.split("user=")[1].split("&")[0]
                rows = []
                pnl = {self.wallet_sharp: 6000.0, self.wallet_mm: -10000.0,
                       self.wallet_late: -4000.0}.get(user)
                if pnl is not None:
                    for ev in self.events:
                        m = ev["markets"][0]
                        rows.append({"condition_id": m["conditionId"],
                                     "realized_pnl": pnl})
                return {"data": rows, "pagination": {"next_cursor": None, "has_more": False}}
            return None

        http.set_fetcher(fake)

    def tearDown(self):
        http.set_fetcher(None)
        http.reset_stats()

    def test_end_to_end_mocked(self):
        rc = exp038.main(["slate", "--root", self.tmp])
        self.assertEqual(rc, 0)
        slate = store.read_json(os.path.join(self.tmp, "midterms", "slate.json"))
        self.assertEqual(slate["n_markets"], 5)

        rc = exp038.main(["collect", "--root", self.tmp])
        self.assertEqual(rc, 0)
        rc = exp038.main(["reconcile", "--root", self.tmp])
        self.assertEqual(rc, 0)
        rc = exp038.main(["score", "--root", self.tmp])
        self.assertEqual(rc, 0)

        scores = store.read_json(os.path.join(self.tmp, "midterms", "scores.json"))
        follow = store.read_json(os.path.join(self.tmp, "midterms", "follow-list.json"))
        self.assertIn(self.wallet_mm, follow["mm_removed"])
        self.assertNotIn(self.wallet_late, follow["qualifiers"])
        # sharp has 5 races, all under 50c so differentiated, positive skill
        sharp = next(w for w in scores["wallets"] if w["wallet"] == self.wallet_sharp)
        self.assertTrue(sharp["qualifies"])
        self.assertEqual(sharp["n_races"], 5)
        self.assertGreater(sharp["score"]["logloss_adv"], 0)
        self.assertGreater(sharp["score"]["brier_skill"], 0)
        late = next(w for w in scores["wallets"] if w["wallet"] == self.wallet_late)
        self.assertFalse(late.get("qualifies"))
        self.assertEqual(late.get("n_races") or 0, 0)

        rc = exp038.main(["summary", "--root", self.tmp])
        self.assertEqual(rc, 0)
        with open(os.path.join(self.tmp, "midterms", "summary.md")) as fh:
            text = fh.read()
        self.assertNotIn(self.wallet_sharp, text)
        self.assertIn("Qualifiers", text)

    def test_store_refuses_repo_wallet_write(self):
        path = os.path.join(ROOT, "wallets.json")
        with self.assertRaises(RuntimeError):
            store.write_json(path, {"wallet": self.wallet_sharp}, wallet_level=True)


class Differentiated(unittest.TestCase):
    def test_underdog_counts(self):
        race = {"lead": {"entry": 0.42, "party": "D", "side": "yes"}}
        self.assertTrue(exp038._differentiated(race, "D"))

    def test_against_majority_party(self):
        race = {"lead": {"entry": 0.70, "party": "R", "side": "yes"}}
        self.assertTrue(exp038._differentiated(race, "D"))
        race2 = {"lead": {"entry": 0.70, "party": "D", "side": "yes"}}
        self.assertFalse(exp038._differentiated(race2, "D"))


if __name__ == "__main__":
    unittest.main()
