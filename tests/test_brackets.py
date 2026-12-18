"""python3 -m unittest tests/test_brackets.py  (needs no network)"""
import http.client, json, math, os, random, sys, tempfile, threading, time, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "brackets"))
import engine as E
import feeds as F
import server, store
from tournaments import LAYOUTS


def seeded(L):
    return ["%s%d" % s if s else None for s in L.slots]


def rand_strengths(field, seed=1):
    r = random.Random(seed)
    return {t: r.gauss(0, 0.6) for t in field if t}


class Odds(unittest.TestCase):
    def test_american(self):
        self.assertEqual(E.american(0.6), -150)
        self.assertEqual(E.american(0.25), 300)
        self.assertAlmostEqual(E.from_american(-150), 0.6)
        self.assertAlmostEqual(E.from_american(300), 0.25)
        for bad in (0, 50, -99, float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                E.from_american(bad)

    def test_series(self):
        p = 0.6
        exact = sum(math.comb(3 + k, k) * p ** 4 * (1 - p) ** k for k in range(4))
        self.assertAlmostEqual(E.series(E.logit(p), 0, "N" * 7, 4, 4), exact)
        self.assertGreater(E.series(0.0, 0.3, E.HOME7, 4, 4), 0.5)   # home edge
        self.assertAlmostEqual(E.series(0.0, 0, "N" * 4, 1, 4), 1 - 0.5 ** 4)  # 3-0 up


class Structure(unittest.TestCase):
    def test_official_layouts(self):
        for name, L in LAYOUTS.items():
            f = seeded(L)
            teams = [t for t in f if t]
            self.assertEqual(len(teams), len(set(teams)), name)
            reach = E.Pricer(L, f, rand_strengths(f), 0.2).reach()
            for r, row in enumerate(reach):
                self.assertAlmostEqual(sum(row.values()), L.n / 2 ** (r + 1), msg=(name, r))

    def test_reach_matches_simulation(self):
        """Exact NFL numbers, reseeding included, against 40k played-out brackets."""
        L = LAYOUTS["nfl"]
        f = seeded(L)
        P = E.Pricer(L, f, rand_strengths(f), 0.25)
        reach, rng, n, wins = P.reach(), random.Random(7), 40000, {}
        for _ in range(n):
            for r, row in enumerate(P.autofill([], "odds", rng)):
                for t in row:
                    if t:
                        wins[r, t] = wins.get((r, t), 0) + 1
        for r in (1, 2, 3):
            for t, p in reach[r].items():
                self.assertAlmostEqual(wins.get((r, t), 0) / n, p, delta=0.012)

    def test_nfl_reseeds(self):
        L = LAYOUTS["nfl"]
        f = seeded(L)
        P = E.Pricer(L, f, {})
        first = [None, "AFC4", "AFC6", "AFC2", None, "NFC4", "NFC3", "NFC7"]
        g = P.walk([first])[1]
        self.assertEqual([(x["a"], x["b"]) for x in g],
                         [("AFC1", "AFC6"), ("AFC2", "AFC4"), ("NFC1", "NFC7"), ("NFC3", "NFC4")])
        # AFC3 for AFC6: the 4 seed now visits the 1, and its pick goes along
        g = P.walk([first[:2] + ["AFC3"] + first[3:], ["AFC3", "AFC4"]])[1]
        self.assertEqual([(x["a"], x["b"], x["pick"]) for x in g[:2]],
                         [("AFC1", "AFC4", "AFC4"), ("AFC2", "AFC3", "AFC3")])


class Picks(unittest.TestCase):
    def setUp(self):
        self.L = E.custom_layout(4)
        self.f = ["a", "d", "b", "c"]
        self.P = E.Pricer(self.L, self.f, {"a": 1.0, "b": 0.5, "c": 0.0, "d": -1.0})

    def test_every_bracket_sums_to_one(self):
        tot = 0
        for x in "ad":
            for y in "bc":
                for z in (x, y):
                    tot += self.P.price([[x, y], [z]])["prob"]
        self.assertAlmostEqual(tot, 1)

    def test_changing_a_pick_clears_what_followed(self):
        out = self.P.price([["d", "b"], ["a"]])
        self.assertIsNone(out["champion"])
        self.assertEqual((out["picked"], out["total"]), (2, 3))

    def test_order_of_precedence(self):
        key = ("a", "d")
        P = E.Pricer(self.L, self.f, self.P.s, ml={key: {"p": .7, "home": "a"}})
        self.assertEqual(P.p(0, "a", "d"), (.7, "ml"))
        P.lines = {key: .9}
        self.assertEqual(P.p(0, "a", "d")[1], "yours")
        self.assertAlmostEqual(P.p(0, "d", "a")[0], .1)
        P.results = {key: (0, 1)}
        self.assertEqual(P.p(0, "a", "d"), (0.0, "result"))
        self.assertEqual(P.price([["d", "b"]])["points"], 10)
        self.assertEqual(P.price([["a", "b"]])["prob"], 0)

    def test_series_score_and_moneyline(self):
        L = LAYOUTS["nba"]
        f = seeded(L)
        key = ("East1", "East8")
        even = E.Pricer(L, f, {}, 0.3).p(0, *key)[0]
        up = E.Pricer(L, f, {}, 0.3, results={key: (3, 0)}).p(0, *key)[0]
        self.assertGreater(up, even)
        # a home line equal to home advantage means level teams
        ml = {key: {"p": E.expit(0.3), "home": "East1"}}
        self.assertAlmostEqual(E.Pricer(L, f, {}, 0.3, ml=ml).p(0, *key)[0], even, 4)


class Fit(unittest.TestCase):
    def test_recovers_known_strengths(self):
        for name, L in LAYOUTS.items():
            f = seeded(L)
            scale = {"nba": .5, "nhl": .4, "mlb": .4}.get(name, 1)
            s = {t: v * scale for t, v in rand_strengths(f).items()}
            reach = E.Pricer(L, f, s, 0.2).reach()
            got, miss, _ = E.fit(L, f, dict(enumerate(reach)), home=0.2)
            self.assertLess(miss, 0.006, name)
            top = sorted(s, key=s.get)[-3:]
            for t in top[1:]:
                self.assertAlmostEqual(got[t] - got[top[0]], s[t] - s[top[0]], delta=0.12, msg=name)


    def test_fair_removes_margin(self):
        q = {"a": .6, "b": .3, "c": .2, "d": .02}
        out = E.fair(q, 1)
        self.assertAlmostEqual(sum(out.values()), 1)
        self.assertLess(out["d"] / q["d"], out["a"] / q["a"])     # longshots give up more
        self.assertAlmostEqual(sum(E.fair({"bye": 1, "x": .6, "y": .5}, 2).values()), 2)


class Feeds(unittest.TestCase):
    def test_quotes(self):
        q = F.quote
        self.assertAlmostEqual(q({"bestBid": .2, "bestAsk": .3}), .25)
        self.assertIsNone(q({"bestAsk": 1}))                    # empty MLB book
        self.assertIsNone(q({"bestBid": .1, "bestAsk": .4}))    # too wide
        self.assertLess(q({"bestAsk": .001}), .001)
        self.assertEqual(q({"closed": True, "outcomePrices": '["0", "1"]'}), 0)

    def test_names(self):
        def t(d, s, n, l):
            return F.espn_team({"displayName": d, "shortDisplayName": s, "name": n, "location": l})
        pro = F.Names([t("LA Clippers", "Clippers", "Clippers", "LA"),
                       t("Los Angeles Lakers", "Lakers", "Lakers", "Los Angeles")])
        self.assertEqual(pro.find("Los Angeles Clippers", loose=True), "la-clippers")
        cfb = F.Names([t("Miami Hurricanes", "Miami", "Hurricanes", "Miami"),
                       t("Miami (OH) RedHawks", "Miami OH", "RedHawks", "Miami (OH)")])
        self.assertEqual(cfb.find("Miami (FL)"), "miami-hurricanes")
        self.assertEqual(cfb.find("Miami (OH)"), "miami-oh-redhawks")
        self.assertIsNone(cfb.find("Ohio State"))

    def test_moneyline_window_and_orientation(self):
        ev = {"window": ("2026-12-18", "2027-01-27")}
        def game(start, bid):
            return {"title": "Zed vs. Abe", "startTime": start, "slug": "x", "markets": [
                {"sportsMarketType": "moneyline", "outcomes": '["Zed", "Abe"]', "bestBid": bid, "bestAsk": bid + .02}]}
        out = F.moneylines([game("2026-12-19T01:00:00Z", .59), game("2026-11-01T01:00:00Z", .1)], ev, F.tid)
        self.assertEqual(list(out), [("abe", "zed")])
        self.assertAlmostEqual(out["abe", "zed"]["p"], .4)
        self.assertEqual(out["abe", "zed"]["home"], "abe")


class Server(unittest.TestCase):
    """The real HTTP server on a spare port, with a made-up four-team event."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        store.ITER = 1000
        T = {i: {"id": i, "name": i.title(), "short": i.title(), "color": None, "title": .25,
                 "out": False, "priced": True} for i in "abcd"}
        snap = dict(id="other", name="Test", at=time.time() + 9e9, teams=T, layout=E.custom_layout(4), size=4,
                    field=["a", "d", "b", "c"], strength={"a": 1., "b": .5, "c": 0., "d": -1.},
                    default=-2., home=0., best_of=1, ml={}, results={}, notes=[], field_note=None, sources=[],
                    estimated=False, available=True)
        F._snaps["other"] = snap
        cls.srv = server.make(port=0, home=cls.tmp.name)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.tmp.cleanup()

    def setUp(self):
        self.srv.limiter.hits.clear()

    def call(self, method, path, body=None, sid=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_port, timeout=10)
        hd = {"Content-Type": "application/json", **{k.replace("_", "-"): v for k, v in headers.items()}}
        if sid:
            hd["Cookie"] = "sid=" + sid
        c.request(method, path, None if body is None else json.dumps(body), hd)
        r = c.getresponse()
        raw, cookie = r.read(), r.getheader("Set-Cookie") or ""
        c.close()
        data = json.loads(raw) if "json" in r.getheader("Content-Type") else raw
        return r.status, data, cookie

    def user(self, name):
        st, _, ck = self.call("POST", "/api/signup", {"name": name, "password": "correct horse"})
        self.assertEqual(st, 200)
        self.assertIn("HttpOnly", ck)
        return ck.split("sid=")[1].split(";")[0]

    SPEC = {"event": "other", "size": 4, "field": ["a", "d", "b", "c"], "picks": [["a", "b"], ["a"]],
            "lines": [["a", "d", -300]]}

    def test_price(self):
        st, d, _ = self.call("POST", "/api/price", self.SPEC)
        self.assertEqual((st, d["picked"], d["champion"]), (200, 3, "a"))
        self.assertAlmostEqual(d["games"][0][0]["pa"], .75)
        self.assertAlmostEqual(d["prob"], .75 * E.expit(.5) ** 2)

    def test_bad_input_is_refused(self):
        bad = [{"event": "nope"}, {**self.SPEC, "size": 5}, {**self.SPEC, "field": ["a"]},
               {**self.SPEC, "field": ["a", "a", "b", "c"]}, {**self.SPEC, "lines": [["a", "d", 20]]},
               {**self.SPEC, "lines": [["a"]]}, {**self.SPEC, "field": [1, 2, 3, 4]}, {**self.SPEC, "picks": "x"}]
        for b in bad:
            st, d, _ = self.call("POST", "/api/price", b)
            self.assertIn(st, (400, 404), b)
            self.assertIn("error", d)
        st, d, _ = self.call("POST", "/api/price", {**self.SPEC, "picks": [[{"x": 1}, 7], None]})
        self.assertEqual((st, d["picked"]), (200, 0))

    def test_typed_names(self):
        st, d, _ = self.call("POST", "/api/price", {**self.SPEC, "field": ["a", "<b>Zed</b>", "B", "c"], "picks": []})
        self.assertEqual((st, d["spec"]["field"][1:3]), (200, ["<b>Zed</b>", "b"]))

    def test_accounts_and_privacy(self):
        ann, bob = self.user("ann"), self.user("bob")
        self.assertEqual(self.call("POST", "/api/signup", {"name": "ANN", "password": "correct horse"})[0], 409)
        self.assertEqual(self.call("POST", "/api/brackets", self.SPEC)[0], 401)
        st, b, _ = self.call("POST", "/api/brackets", {**self.SPEC, "name": "Mine"}, ann)
        self.assertEqual((st, b["name"], b["body"]["picks"]), (200, "Mine", [["a", "b"], ["a"]]))
        path = "/api/brackets/" + b["id"]
        # private: nobody else can read, change, share or delete it
        self.assertEqual(self.call("GET", path, sid=bob)[0], 404)
        self.assertEqual(self.call("PUT", path, self.SPEC, bob)[0], 404)
        self.assertEqual(self.call("PUT", path + "/share", {"on": True}, bob)[0], 404)
        self.assertEqual(self.call("DELETE", path, {}, bob)[0], 404)
        # shared: anyone can read, still only ann can change
        self.call("PUT", path + "/share", {"on": True}, ann)
        st, d, _ = self.call("GET", path)
        self.assertEqual((st, d["mine"], d["owner"]), (200, False, "ann"))
        self.assertEqual(self.call("PUT", path, self.SPEC, bob)[0], 404)
        self.call("PUT", path + "/share", {"on": False}, ann)
        self.assertEqual(self.call("GET", path)[0], 404)
        self.call("POST", "/api/logout", {}, ann)
        self.assertEqual(self.call("GET", path, sid=ann)[0], 404)

    def test_login_limits_and_origin(self):
        self.user("carl")
        wrong = {"name": "carl", "password": "nope nope"}
        for _ in range(server.TRIES):
            self.assertEqual(self.call("POST", "/api/login", wrong)[0], 401)
        self.assertEqual(self.call("POST", "/api/login", {"name": "carl", "password": "correct horse"})[0], 429)
        self.assertEqual(self.call("POST", "/api/price", self.SPEC, Origin="https://evil.example")[0], 403)
        self.assertEqual(self.call("POST", "/api/price", self.SPEC, Content_Type="text/plain")[0], 415)

    def test_passwords_are_not_stored(self):
        self.user("dana")
        with self.srv.store.db() as c:
            row = c.execute("SELECT * FROM users WHERE name='dana'").fetchone()
        self.assertNotIn(b"correct horse", bytes(row["hash"]) + bytes(row["salt"]))

    def test_files(self):
        self.assertEqual(self.call("GET", "/")[0], 200)
        for p in ("/../store.py", "/server.py", "/b/short", "/api/nope"):
            self.assertEqual(self.call("GET", p)[0], 404, p)


if __name__ == "__main__":
    unittest.main()
