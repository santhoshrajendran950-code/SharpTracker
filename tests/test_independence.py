"""python3 -m unittest tests/test_independence.py  (needs no network)"""
import os
import sys
import tempfile
import unittest
from io import StringIO

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "production"))

import independence as I
import check as chk


LEAD = "0xaaa"
COPY = "0xbbb"
IND1 = "0xccc"
IND2 = "0xddd"
OWNER2 = "0xeee"


def buy(wallet, market, outcome, ts, usd=1000):
    return {"wallet": wallet, "market": market, "outcome": outcome,
            "side": "BUY", "timestamp": ts, "usdcSize": usd, "type": "TRADE"}


def leader_copycat_trades(n=5, lag=40, t0=1_700_000_000):
    """Lead enters n markets; copycat follows each one `lag` seconds later."""
    rows = []
    for i in range(n):
        m = "mkt-%d" % i
        t = t0 + i * 10_000
        rows.append(buy(LEAD, m, "yes", t))
        rows.append(buy(COPY, m, "yes", t + lag))
    return rows


def hit(wallet, slug="game-1", side="Jazz", market="Jazz vs Pelicans",
        hold=5.0, vs_hist=3.0):
    return {
        "wallet": wallet, "slug": slug, "market": market, "side": side,
        "conv": 80, "hold": hold, "pnl": 300_000, "stake": 5_000, "entry": 0.60,
        "decided": False, "two_sided": False, "hist_ok": True, "vs_hist": vs_hist,
        "user": wallet[:8],
    }


class DetectCopycats(unittest.TestCase):
    def test_leader_vs_copycat_flags_follower_only(self):
        links = I.detect_copycats(leader_copycat_trades())
        self.assertEqual(len(links), 1)
        self.assertEqual(links[0]["follower"], COPY)
        self.assertEqual(links[0]["leader"], LEAD)
        self.assertEqual(links[0]["follows"], 5)
        self.assertGreaterEqual(links[0]["follow_rate"], 0.99)
        model = I.build_model(leader_copycat_trades())
        self.assertEqual(model.representative(COPY), LEAD)
        self.assertEqual(model.representative(LEAD), LEAD)
        self.assertEqual(model.independent_count([LEAD, COPY]), 1)

    def test_simultaneous_independent_entry_stays_two_votes(self):
        rows = []
        t0 = 1_700_000_000
        for i in range(5):
            m = "mkt-%d" % i
            t = t0 + i * 10_000
            # 2 seconds apart, inside the simultaneous window, mixed order
            if i % 2 == 0:
                rows.append(buy(IND1, m, "yes", t))
                rows.append(buy(IND2, m, "yes", t + 2))
            else:
                rows.append(buy(IND2, m, "yes", t))
                rows.append(buy(IND1, m, "yes", t + 2))
        links = I.detect_copycats(rows)
        self.assertEqual(links, [])
        model = I.build_model(rows)
        self.assertEqual(model.independent_count([IND1, IND2]), 2)

    def test_same_markets_outside_lag_are_independent(self):
        rows = []
        t0 = 1_700_000_000
        for i in range(5):
            m = "mkt-%d" % i
            t = t0 + i * 10_000
            rows.append(buy(IND1, m, "yes", t))
            rows.append(buy(IND2, m, "yes", t + 3_600))  # 1h later, lag is 15m
        self.assertEqual(I.detect_copycats(rows), [])
        self.assertEqual(I.build_model(rows).independent_count([IND1, IND2]), 2)

    def test_opposite_outcomes_are_not_mirrors(self):
        rows = []
        t0 = 1_700_000_000
        for i in range(5):
            m = "mkt-%d" % i
            t = t0 + i * 10_000
            rows.append(buy(LEAD, m, "yes", t))
            rows.append(buy(COPY, m, "no", t + 30))
        self.assertEqual(I.detect_copycats(rows), [])

    def test_symmetric_timing_does_not_discard_either_wallet(self):
        # Each wallet leads on some markets and follows on others: no asymmetry.
        rows = []
        t0 = 1_700_000_000
        for i in range(6):
            m = "mkt-%d" % i
            t = t0 + i * 10_000
            if i < 3:
                rows.append(buy(IND1, m, "yes", t))
                rows.append(buy(IND2, m, "yes", t + 40))
            else:
                rows.append(buy(IND2, m, "yes", t))
                rows.append(buy(IND1, m, "yes", t + 40))
        self.assertEqual(I.detect_copycats(rows), [])
        self.assertEqual(I.build_model(rows).independent_count([IND1, IND2]), 2)

    def test_cascade_collapses_to_the_original_leader(self):
        mid = "0xabc"
        rows = []
        t0 = 1_700_000_000
        for i in range(4):
            m = "mkt-%d" % i
            t = t0 + i * 10_000
            rows.append(buy(LEAD, m, "yes", t))
            rows.append(buy(mid, m, "yes", t + 30))
            rows.append(buy(COPY, m, "yes", t + 60))
        model = I.build_model(rows)
        self.assertEqual(model.independent_count([LEAD, mid, COPY]), 1)
        self.assertEqual(model.representative(COPY), LEAD)
        self.assertEqual(model.representative(mid), LEAD)

    def test_activity_rows_use_outcome_not_buy_sell_side(self):
        rows = []
        t0 = 1_700_000_000
        for i in range(4):
            m = "cond-%d" % i
            t = t0 + i * 8_000
            rows.append({"wallet": LEAD, "conditionId": m, "outcome": "Yes",
                         "side": "BUY", "timestamp": t, "type": "TRADE"})
            rows.append({"wallet": COPY, "conditionId": m, "outcome": "Yes",
                         "side": "BUY", "timestamp": t + 25, "type": "TRADE"})
        links = I.detect_copycats(rows)
        self.assertEqual(len(links), 1)
        self.assertEqual(links[0]["follower"], COPY)

    def test_sells_and_later_adds_do_not_move_the_entry_clock(self):
        rows = leader_copycat_trades()
        # copycat adds later; first buy is what counts
        rows.append(buy(COPY, "mkt-0", "yes", 1_700_000_000 + 500))
        rows.append({"wallet": COPY, "market": "mkt-0", "outcome": "yes",
                     "side": "SELL", "timestamp": 1_700_000_100, "type": "TRADE"})
        links = I.detect_copycats(rows)
        self.assertEqual(len(links), 1)
        self.assertEqual(links[0]["median_lag_s"], 40)


class Clusters(unittest.TestCase):
    def test_external_owner_cluster_collapses_without_trade_mirroring(self):
        labels = {
            LEAD: {"cluster": "owner-1", "source": "arkham"},
            OWNER2: {"cluster": "owner-1", "source": "arkham"},
            IND1: {"cluster": "owner-2", "source": "dune"},
        }
        model = I.build_model(trades=[], labels=labels)
        self.assertEqual(model.independent_count([LEAD, OWNER2]), 1)
        self.assertEqual(model.independent_count([LEAD, OWNER2, IND1]), 2)

    def test_behavioral_link_unions_with_external_cluster(self):
        labels = {COPY: {"cluster": "owner-9", "source": "csv"},
                  OWNER2: {"cluster": "owner-9", "source": "csv"}}
        model = I.build_model(leader_copycat_trades(), labels)
        # COPY mirrors LEAD, and COPY shares an owner label with OWNER2
        self.assertEqual(model.independent_count([LEAD, COPY, OWNER2]), 1)
        self.assertEqual(model.representative(OWNER2), LEAD)

    def test_json_loader(self):
        fd, path = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        try:
            with open(path, "w") as f:
                f.write('{"%s": "fund-a", "%s": {"cluster": "fund-a", "source": "arkham"}}'
                        % (LEAD, OWNER2))
            labels = I.load_cluster_labels(path)
            self.assertEqual(labels[LEAD]["cluster"], "fund-a")
            self.assertEqual(labels[OWNER2]["source"], "arkham")
        finally:
            os.unlink(path)

    def test_csv_loader(self):
        fd, path = tempfile.mkstemp(suffix=".csv")
        os.close(fd)
        try:
            with open(path, "w") as f:
                f.write("wallet,cluster_id,source\n")
                f.write("%s,fund-a,dune\n" % LEAD)
                f.write("%s,fund-a,dune\n" % OWNER2)
            labels = I.load_cluster_labels(path)
            self.assertEqual(labels[LEAD]["cluster"], "fund-a")
            self.assertEqual(labels[OWNER2]["source"], "dune")
        finally:
            os.unlink(path)


class ConsensusIntegration(unittest.TestCase):
    def test_mark_consensus_without_model_counts_distinct_wallets(self):
        hits = [hit(LEAD), hit(COPY), hit(IND1)]
        chk.mark_consensus(hits)
        self.assertEqual(hits[0]["consensus"], 3)
        self.assertEqual(hits[0]["consensus_raw"], 3)

    def test_mark_consensus_collapses_copycat_pair(self):
        model = I.build_model(leader_copycat_trades())
        hits = [hit(LEAD), hit(COPY), hit(IND1)]
        I.stamp_hits(hits, model)
        chk.mark_consensus(hits, indep=model)
        self.assertEqual(hits[0]["consensus_raw"], 3)
        self.assertEqual(hits[0]["consensus"], 2)
        self.assertEqual(hits[1]["copycat_of"], LEAD)

    def test_mark_xgate_copycat_pair_is_one_sharp(self):
        model = I.build_model(leader_copycat_trades())
        hits = [hit(LEAD), hit(COPY)]
        chk.mark_xgate(hits, indep=None)
        self.assertEqual(hits[0]["xg_sharps"], 2)
        self.assertTrue(hits[0]["xg_ok"])
        chk.mark_xgate(hits, indep=model)
        self.assertEqual(hits[0]["xg_sharps_raw"], 2)
        self.assertEqual(hits[0]["xg_sharps"], 1)
        self.assertFalse(hits[0]["xg_ok"])

    def test_opposed_copycats_count_as_one_opponent(self):
        model = I.build_model(leader_copycat_trades())
        hits = [hit(IND1, side="Jazz"),
                hit(LEAD, side="Pelicans"),
                hit(COPY, side="Pelicans")]
        chk.mark_consensus(hits, indep=model)
        jazz = next(h for h in hits if h["side"] == "Jazz")
        self.assertEqual(jazz["opposed_raw"], 2)
        self.assertEqual(jazz["opposed"], 1)

    def test_independent_pair_still_clears_xgate(self):
        rows = []
        t0 = 1_700_000_000
        for i in range(5):
            rows.append(buy(IND1, "mkt-%d" % i, "yes", t0 + i * 10_000))
            rows.append(buy(IND2, "mkt-%d" % i, "yes", t0 + i * 10_000 + 2))
        model = I.build_model(rows)
        hits = [hit(IND1), hit(IND2)]
        chk.mark_xgate(hits, indep=model)
        self.assertEqual(hits[0]["xg_sharps"], 2)
        self.assertTrue(hits[0]["xg_ok"])


class DryRunAndConfig(unittest.TestCase):
    def test_report_names_follower_and_leader(self):
        model = I.build_model(leader_copycat_trades())
        buf = StringIO()
        I.report(model, file=buf)
        text = buf.getvalue()
        self.assertIn("COPYCAT", text)
        self.assertIn(COPY, text)
        self.assertIn(LEAD, text)
        self.assertIn("mirrors", text)

    def test_cli_dry_run_does_not_write_store(self):
        fd, trades = tempfile.mkstemp(suffix=".jsonl")
        os.close(fd)
        store = trades + ".store.json"
        try:
            with open(trades, "w") as f:
                for row in leader_copycat_trades():
                    f.write(__import__("json").dumps(row) + "\n")
            rc = I.main(["--trades", trades, "--dry-run", "--write", store])
            self.assertEqual(rc, 0)
            self.assertFalse(os.path.exists(store))
        finally:
            os.unlink(trades)
            if os.path.exists(store):
                os.unlink(store)

    def test_prepare_hits_without_store_is_noop(self):
        hits = [hit(LEAD), hit(COPY)]
        # no independence.json in the test cwd / production dir
        old = os.environ.get("NL_INDEP_STORE")
        os.environ["NL_INDEP_STORE"] = os.path.join(tempfile.gettempdir(),
                                                    "no-such-independence.json")
        try:
            self.assertIsNone(I.prepare_hits(hits))
            chk.mark_consensus(hits)
            self.assertEqual(hits[0]["consensus"], 2)
        finally:
            if old is None:
                os.environ.pop("NL_INDEP_STORE", None)
            else:
                os.environ["NL_INDEP_STORE"] = old

    def test_thresholds_are_configurable(self):
        # lag of 10s should miss a 40s follow
        cfg = I.config(lag_s=10)
        self.assertEqual(I.detect_copycats(leader_copycat_trades(lag=40), cfg), [])
        cfg = I.config(lag_s=60)
        self.assertEqual(len(I.detect_copycats(leader_copycat_trades(lag=40), cfg)), 1)


if __name__ == "__main__":
    unittest.main()
