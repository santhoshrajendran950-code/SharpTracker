"""python3 -m unittest tests/test_live_rules.py  (needs no network)

research/lib/live_rules.py must apply the live rule, not its own idea of it.
These run it against the repo's production/ code, so a change to check.py or
picks.py that the replay does not follow fails here.
"""
import os, random, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("NL_LIVE", os.path.join(ROOT, "production"))   # NL_LIVE=~/.nightly-line tests the live copy
sys.path.insert(0, os.path.join(ROOT, "research", "lib"))
import check as frozen                      # research's frozen copy, must stay importable
import live_rules as LR

L = LR.Live.get()
KICK = 1_800_000_000


def row(wallet, market, side, stake=20_000, entry=0.60, now=None, hold=4.0, pnl=900_000,
        slug="nfl-buf-chi-2026-10-11", t=KICK - 3600, m30=(400_000, 5_000_000), **kw):
    r = {"wallet": wallet, "user": wallet, "slug": slug, "league": "NFL", "game": "Bills vs. Bears",
         "market": market, "side": side, "stake": stake, "entry": entry,
         "now": entry if now is None else now, "t_ts": t, "kickoff_ts": KICK,
         "prior_hold": hold, "prior_pnl": pnl, "prior_vol": 20_000_000, "typical": 15_000, "n_open": 40,
         "vs_typical": stake / 15_000, "dog": entry < 0.5, "fresh": True,
         "chalk": False, "won": True, "clv_entry": 0.01, "asset": f"{market}|{side}"}
    if m30 is not None:
        r["m30_pnl"], r["m30_vol"] = m30
    r.update(kw)
    return r


def history(wallet, n, stake=5_000):
    """n earlier wagers so the career median is trusted."""
    return [row(wallet, f"Old {i}", "Bills", stake=stake, slug=f"nfl-old-{wallet}-{i}",
                t=KICK - 86400 * (i + 2), won=False) for i in range(n)]


class FrozenIsUntouched(unittest.TestCase):
    def test_frozen_check_is_still_the_research_copy(self):
        self.assertFalse(hasattr(frozen, "two_sided_markets"))
        self.assertTrue(hasattr(L.check, "two_sided_markets"))
        self.assertNotEqual(os.path.abspath(frozen.__file__), os.path.abspath(L.check.__file__))


class Hedge(unittest.TestCase):
    """D9: live drops only the market where the wallet is two-sided AT SIZE."""

    def test_small_middle_is_not_a_hedge(self):
        rs = [row("primm", "Bills vs. Bears", "Bears", stake=104_000),
              row("primm", "Spread: Bills (-3.5)", "Bills", stake=3_000)]
        LR.annotate(rs, L)
        self.assertFalse(any(r["two_sided"] for r in rs))

    def test_hedge_is_per_market(self):
        rs = [row("w", "Bills vs. Bears", "Bills", stake=50_000),
              row("w", "Bills vs. Bears", "Bears", stake=40_000),
              row("w", "O/U 44.5", "Over", stake=20_000)]
        LR.annotate(rs, L)
        self.assertEqual([r["two_sided"] for r in rs], [True, True, False])


class Lean(unittest.TestCase):
    """D4: ML and spread on one team are one side; consensus is on the lean."""

    def test_ml_and_spread_count_as_one_side(self):
        rs = [row("a", "Bills vs. Bears", "Bills"), row("b", "Spread: Bills (-3.5)", "Bills")]
        LR.annotate(rs, L)
        self.assertEqual([r["consensus"] for r in rs], [2, 2])

    def test_other_team_spread_opposes(self):
        rs = [row("a", "Bills vs. Bears", "Bills"), row("b", "Spread: Bills (-3.5)", "Bears")]
        LR.annotate(rs, L)
        self.assertEqual([r["opposed"] for r in rs], [1, 1])


class Career(unittest.TestCase):
    """D5: the career median needs wallethist's 20 wagers, point in time."""

    def test_nineteen_is_not_enough(self):
        rs = history("a", 19) + [row("a", "Bills vs. Bears", "Bills")]
        LR.annotate(rs, L)
        self.assertFalse(rs[-1]["hist_ok"])

    def test_twenty_is(self):
        rs = history("a", 20) + [row("a", "Bills vs. Bears", "Bills")]
        LR.annotate(rs, L)
        self.assertTrue(rs[-1]["hist_ok"])
        self.assertAlmostEqual(rs[-1]["vs_hist"], 4.0)

    def test_no_look_ahead(self):
        late = [row("a", f"Later {i}", "Bills", stake=999_999, slug=f"later-{i}", t=KICK + 86400 * (i + 1))
                for i in range(30)]
        rs = history("a", 20) + [row("a", "Bills vs. Bears", "Bills")] + late
        LR.annotate(rs, L)
        self.assertEqual(rs[20]["hist_median"], 5_000)


class ThinCold(unittest.TestCase):
    """D2: the live bars on the last 30 days."""

    def test_thin(self):
        # thin under both the 2026-10-14 rule (prior to the month) and the
        # 2026-11-05 one (inside the month), so it holds whichever is live
        r = row("a", "Bills vs. Bears", "Bills", pnl=300_000, m30=(100_000, 1_500_000))
        LR.annotate([r], L)
        self.assertTrue(r["thin"])
        self.assertFalse(r["board"])

    def test_cold(self):
        r = row("a", "Bills vs. Bears", "Bills", m30=(-200_000, 5_000_000))
        LR.annotate([r], L)
        self.assertTrue(r["cold"])

    def test_unknown_is_reported_and_strict_fails_closed(self):
        r = row("a", "Bills vs. Bears", "Bills", m30=None)
        LR.annotate([r], L)
        self.assertTrue(r["thin_unknown"])
        self.assertTrue(r["board"])
        LR.annotate([r], L, strict_thin=True)
        self.assertFalse(r["board"])


class PickGate(unittest.TestCase):
    """pick_reason() must agree with picks.qualifies() on every row."""

    def test_matches_live_qualifies(self):
        rng = random.Random(3)
        rows = []
        for w in "abcdefghij":
            rows += history(w, rng.choice([5, 25, 25, 25]), stake=rng.choice([500, 5_000, 5_000]))
        sides = [("Bills vs. Bears", "Bills"), ("Spread: Bills (-3.5)", "Bills"),
                 ("Bills vs. Bears", "Bears"), ("O/U 44.5", "Over"), ("1H Bills vs. Bears", "Bills")]
        for g in range(60):
            for w in rng.sample("abcdefghij", rng.choice([2, 3, 4])):
                m, s = rng.choice(sides[:2] * 3 + sides[2:])
                rows.append(row(w, m, s, slug=f"g{g}", stake=rng.choice([3_000, 15_000, 80_000]),
                                entry=rng.uniform(0.3, 0.88), hold=rng.choice([1.0, 2.5, 4.0, 6.0]),
                                n_open=rng.choice([3, 40]), vs_typical=rng.choice([0.05, 1.0, 3.0])))
        LR.annotate(rows, L)
        for r in rows:                       # both sides read the stamped tier
            r["move_tier"] = rng.choice(["toward", "flat", "away"])
        n_ok, n_fail = 0, 0
        for r in rows:
            live_ok, why = L.picks.qualifies(dict(r))
            mine = LR.pick_reason(r, L)
            self.assertEqual(live_ok, mine == "", (why, mine))
            n_ok += live_ok
            n_fail += not live_ok
        self.assertGreater(n_ok, 5)
        self.assertGreater(n_fail, 5)

    def test_one_call_per_game_family(self):
        rows = []
        for w in "ab":
            rows += history(w, 20)
        rows += [row("a", "Bills vs. Bears", "Bills", stake=60_000),
                 row("b", "Spread: Bills (-3.5)", "Bills", stake=60_000)]
        LR.annotate(rows, L)
        for r in rows:
            r["move_tier"] = "toward"
        plays, wf = LR.picks(rows, L)
        self.assertEqual(len(plays), 1)
        self.assertEqual(wf["same game, already have a call"], 1)


class Slate(unittest.TestCase):
    def test_esports_is_not_on_the_live_slate(self):
        r = row("a", "Bills vs. Bears", "Bills", league="ESPORTS")
        LR.annotate([r], L)
        self.assertFalse(r["board"])

    @unittest.skipUnless(hasattr(L.check, "keep_event"), "live slate has no Power 4 filter")
    def test_ncaab_needs_a_power4_side(self):
        a = row("a", "Wright State Raiders vs. Milwaukee Panthers", "Wright State Raiders", league="NCAAB",
                game="Wright State Raiders vs. Milwaukee Panthers", slug="cbb-a")
        b = row("a", "Duke Blue Devils vs. Milwaukee Panthers", "Duke Blue Devils", league="NCAAB",
                game="Duke Blue Devils vs. Milwaukee Panthers", slug="cbb-b")
        LR.annotate([a, b], L)
        self.assertEqual([a["board"], b["board"]], [False, True])


class Grading(unittest.TestCase):
    def test_follower_price(self):
        r = row("a", "Bills vs. Bears", "Bills", entry=0.50, now=0.60)
        self.assertAlmostEqual(LR.flat(r), 1 / 0.615 - 1)
        self.assertAlmostEqual(LR.flat(r, at="entry"), 1 / 0.515 - 1)


if __name__ == "__main__":
    unittest.main()
