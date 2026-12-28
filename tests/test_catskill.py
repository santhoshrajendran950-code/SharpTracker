"""python3 -m unittest tests/test_catskill.py  (needs no network)"""
from __future__ import print_function

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "research"))

from catskill import categories, freshness, hedges, http, rebuild, skill, v2
from catskill.categories import CategorySpec, crypto_daily_unsupported


class SkillMath(unittest.TestCase):
    def test_implied_forecast_moves_five_points(self):
        self.assertAlmostEqual(skill.implied_forecast(0.40), 0.45)
        self.assertAlmostEqual(skill.implied_forecast(0.93), 0.95)  # cap
        self.assertAlmostEqual(skill.clip_px(0.01), 0.05)

    def test_logloss_advantage_positive_when_right(self):
        # Bought the winner at 0.40; forecast 0.45 is closer to 1.
        adv = skill.logloss_advantage(0.40, True)
        self.assertGreater(adv, 0)
        # Same entry, lost: shifting toward the side taken is worse.
        adv_lose = skill.logloss_advantage(0.40, False)
        self.assertLess(adv_lose, 0)

    def test_brier_skill_sign_matches_logloss(self):
        self.assertGreater(skill.brier_skill(0.40, True), 0)
        self.assertLess(skill.brier_skill(0.40, False), 0)

    def test_side_won_no(self):
        self.assertTrue(skill.side_won("no", False))
        self.assertFalse(skill.side_won("yes", False))

    def test_clustered_ci_runs(self):
        rows = [{"race": "a", "stake": 10, "logloss_adv": 0.1},
                {"race": "a", "stake": 10, "logloss_adv": 0.2},
                {"race": "b", "stake": 10, "logloss_adv": -0.1}]
        point, lo, hi = skill.clustered_ci(rows, B=200, seed=1)
        self.assertIsNotNone(point)
        self.assertLessEqual(lo, point)
        self.assertGreaterEqual(hi, point)


class Rebuild(unittest.TestCase):
    def test_buy_sell_average_cost(self):
        rows = [
            {"type": "TRADE", "side": "BUY", "token_id": "t1", "condition_id": "c1",
             "size": 100, "price": 0.40, "usdc_size": 40, "timestamp": 10, "outcome": "Yes"},
            {"type": "TRADE", "side": "SELL", "token_id": "t1", "condition_id": "c1",
             "size": 50, "price": 0.50, "usdc_size": 25, "timestamp": 20, "outcome": "Yes"},
        ]
        book = rebuild.book_at(rows, cutoff_ts=30)
        view = rebuild.position_view(book["t1"])
        self.assertAlmostEqual(view["shares"], 50)
        self.assertAlmostEqual(view["stake"], 20)
        self.assertAlmostEqual(view["entry"], 0.40)

    def test_cutoff_ignores_late_buys(self):
        rows = [
            {"type": "TRADE", "side": "BUY", "token_id": "t1", "condition_id": "c1",
             "size": 100, "price": 0.40, "usdc_size": 40, "timestamp": 10, "outcome": "Yes"},
            {"type": "TRADE", "side": "BUY", "token_id": "t1", "condition_id": "c1",
             "size": 100, "price": 0.80, "usdc_size": 80, "timestamp": 50, "outcome": "Yes"},
        ]
        view = rebuild.position_view(rebuild.book_at(rows, cutoff_ts=30)["t1"])
        self.assertAlmostEqual(view["shares"], 100)
        self.assertAlmostEqual(view["stake"], 40)

    def test_split_merge_redeem_pnl(self):
        rows = [
            {"type": "SPLIT", "token_id": "t1", "condition_id": "c1",
             "size": 10, "usdc_size": 10, "timestamp": 1},
            {"type": "MERGE", "token_id": "t1", "condition_id": "c1",
             "size": 10, "usdc_size": 10, "timestamp": 2},
            {"type": "TRADE", "side": "BUY", "token_id": "t2", "condition_id": "c1",
             "size": 10, "price": 0.4, "usdc_size": 4, "timestamp": 3, "outcome": "Yes"},
            {"type": "REDEEM", "token_id": "t2", "condition_id": "c1",
             "size": 10, "usdc_size": 10, "timestamp": 9},
        ]
        self.assertAlmostEqual(rebuild.realized_pnl(rows), 6.0)
        book = rebuild.book_at(rows, cutoff_ts=5)
        self.assertTrue(book["t1"]["uncertain"])

    def test_reconcile_tolerance(self):
        ok = rebuild.reconcile_sample([
            {"wallet": "0x1", "rebuilt": 100.0, "reported": 105.0},
        ])
        self.assertTrue(ok["ok"])
        bad = rebuild.reconcile_sample([
            {"wallet": "0x1", "rebuilt": 100.0, "reported": 200.0},
        ])
        self.assertFalse(bad["ok"])


class Hedges(unittest.TestCase):
    def test_two_sided_is_mm(self):
        legs = [
            {"condition_id": "c1", "side": "yes", "stake": 3000},
            {"condition_id": "c1", "side": "no", "stake": 3000},
        ]
        self.assertTrue(hedges.is_market_maker(legs))

    def test_neg_risk_two_yes_dropped_unless_dominant(self):
        legs = [
            {"condition_id": "c1", "side": "yes", "stake": 3000},
            {"condition_id": "c2", "side": "yes", "stake": 2800},
        ]
        kept, flag = hedges.resolve_event(legs, neg=True)
        self.assertEqual(flag, "HEDGE")
        self.assertEqual(kept, [])
        legs[0]["stake"] = 10000
        kept, flag = hedges.resolve_event(legs, neg=True)
        self.assertEqual(flag, "hedged")
        self.assertEqual(len(kept), 1)


class Freshness(unittest.TestCase):
    def test_fresh_share_from_recent_buys(self):
        cutoff = 1_000_000
        trades = [
            {"token_id": "t1", "side": "BUY", "size": 100, "price": 0.5,
             "usdc_size": 50, "timestamp": cutoff - 8 * 86400},
            {"token_id": "t1", "side": "BUY", "size": 100, "price": 0.5,
             "usdc_size": 50, "timestamp": cutoff - 2 * 86400},
        ]
        m = freshness.measure(trades, "t1", cutoff, stake=100)
        self.assertAlmostEqual(m["fresh_share"], 0.5)
        self.assertTrue(m["fresh"])


class Categories(unittest.TestCase):
    def test_crypto_daily_flagged(self):
        ev = {"title": "Bitcoin above 112K on September 15?",
              "slug": "bitcoin-above-112k-on-september-15",
              "tags": [{"slug": "crypto"}, {"slug": "bitcoin"}]}
        self.assertTrue(crypto_daily_unsupported(ev))

    def test_crypto_daily_category_refused(self):
        with self.assertRaises(ValueError) as ctx:
            CategorySpec.from_name("CRYPTO_DAILY")
        self.assertIn("unsupported", str(ctx.exception).lower())

    def test_politics_alias(self):
        spec = CategorySpec.from_name("politics")
        self.assertEqual(spec.name, "POLITICS")
        self.assertIn("geopolitics", spec.tags)


class V2Paging(unittest.TestCase):
    def tearDown(self):
        http.set_fetcher(None)
        http.reset_stats()

    def test_cursor_walk(self):
        pages = {
            None: {"data": [{"proxy_wallet": "0xa", "n": 1}],
                   "pagination": {"next_cursor": "c2", "has_more": True}},
            "c2": {"data": [{"proxy_wallet": "0xb", "n": 2}],
                   "pagination": {"next_cursor": None, "has_more": False}},
        }

        def fake(url):
            self.assertIn("/v2/trades", url)
            self.assertNotIn("offset=", url)
            cursor = None
            if "cursor=" in url:
                cursor = url.split("cursor=")[1].split("&")[0]
            return pages[cursor]

        http.set_fetcher(fake)
        rows, fail, trunc = v2.trades(condition="0xabc", taker_only=False)
        self.assertFalse(fail)
        self.assertFalse(trunc)
        self.assertEqual([r["proxy_wallet"] for r in rows], ["0xa", "0xb"])

    def test_v1_url_refused(self):
        with self.assertRaises(RuntimeError):
            http.get("https://data-api.polymarket.com/positions?user=0x1")

    def test_goldsky_refused(self):
        with self.assertRaises(RuntimeError):
            http.get("https://api.goldsky.com/api/public/project/subgraphs/foo")


if __name__ == "__main__":
    unittest.main()
