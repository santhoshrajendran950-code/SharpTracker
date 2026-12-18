"""
Bracket maths: layouts, matchup prices, round-by-round odds, futures fit.

No I/O. Every probability the app shows comes from Pricer.p(), which takes the
first of these that applies to a matchup:

    result    the game or series is over (a live series keeps its score)
    yours     a line the user typed in
    ml        a posted moneyline for that game
    model     strength difference, plus home advantage where there is a host

Strengths are per-game log-odds, fitted by fit() so that the official bracket
gives each team the title (and conference) chance its futures price implies.
"""
import math
import random
from functools import lru_cache
from itertools import product

POINTS = [10, 20, 40, 80, 160, 320, 640]
HOME7, HOME7_MLB, HOME5, HOME3 = "HHAAHAH", "HHAAAHH", "HHAAH", "HHH"


def logit(p):
    p = min(max(p, 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


def expit(x):
    return 1 / (1 + math.exp(-x)) if x > -700 else 0.0


def american(p):
    """Fair American odds for a probability; None when there is no price."""
    if not p or p >= 1:
        return None
    return -round(100 * p / (1 - p)) if p >= 0.5 else round(100 * (1 - p) / p)


def from_american(a):
    a = float(a)
    if abs(a) < 100 or not math.isfinite(a):
        raise ValueError("American odds are +100 or higher, or -100 or lower")
    return 100 / (a + 100) if a > 0 else -a / (-a + 100)


@lru_cache(maxsize=200_000)
def series(delta, home, pattern, need_a, need_b):
    """P(a wins the series). `pattern` is the venue of each game left, from
    a's side: H home, A away, N neutral."""
    if need_a <= 0:
        return 1.0
    if need_b <= 0:
        return 0.0
    v, rest = pattern[0], pattern[1:]
    g = expit(delta + (home if v == "H" else -home if v == "A" else 0))
    return (g * series(delta, home, rest, need_a - 1, need_b)
            + (1 - g) * series(delta, home, rest, need_a, need_b - 1))


def seed_order(n):
    order = [1]
    while len(order) < n:
        m = len(order) * 2 + 1
        order = [x for s in order for x in (s, m - s)]
    return order


def rnd(name, best_of=1, venue=None):
    return {"name": name, "best_of": best_of, "venue": venue}


class Layout:
    """slots: [(section, seed) or None for a bye], length a power of two.
    A reseeding layout has 8-slot sections and reseeds once, after round 1."""

    def __init__(self, slots, rounds, reseed=False):
        self.slots, self.rounds, self.reseed = slots, rounds, reseed
        self.n = len(slots)
        self.sections = list(dict.fromkeys(s[0] for s in slots if s))
        assert 2 ** len(rounds) == self.n

    def describe(self):
        return {"slots": [list(s) if s else None for s in self.slots],
                "rounds": self.rounds, "reseed": self.reseed, "sections": self.sections,
                "points": POINTS[:len(self.rounds)]}


def custom_layout(size, best_of=1):
    names = {1: "Final", 2: "Semifinals", 4: "Quarterfinals"}
    rounds, g = [], size // 2
    while g:
        rounds.append(rnd(names.get(g, "Round of %d" % (2 * g)), best_of))
        g //= 2
    return Layout([("", s) for s in seed_order(size)], rounds)


class Pricer:
    def __init__(self, layout, field, strength, home=0.0, ml=None, results=None,
                 lines=None, default=0.0):
        self.L, self.field, self.s = layout, field, strength
        self.home, self.ml, self.results = home, ml or {}, results or {}
        self.lines, self.default = lines or {}, default
        self.seed = {t: layout.slots[i] for i, t in enumerate(field) if t}

    def p(self, r, a, b):
        """(P(a beats b) in round r, source)."""
        R = self.L.rounds[r]
        need = R["best_of"] // 2 + 1
        key = (a, b) if a < b else (b, a)
        won = self.results.get(key)
        wa, wb = (won if a < b else won[::-1]) if won else (0, 0)
        if wa >= need:
            return 1.0, "result"
        if wb >= need:
            return 0.0, "result"
        if key in self.lines:
            q = self.lines[key]
            return (q if a < b else 1 - q), "yours"
        delta = self.s.get(a, self.default) - self.s.get(b, self.default)
        src = "model"
        ml = self.ml.get(key)
        if ml:
            q = ml["p"] if a < b else 1 - ml["p"]
            if need == 1:
                return q, "ml"
            if not ml.get("live"):      # strip the venue, then price the series
                delta = logit(q) - self.home * (1 if ml["home"] == a else -1)
                src = "ml"
        venue = R["venue"] or "N" * R["best_of"]
        (ca, sa), (cb, sb) = self.seed[a], self.seed[b]
        if ca != cb or sa == sb:        # no host is known across conferences
            venue = "N" * R["best_of"]
        elif sb < sa:
            venue = venue.translate(str.maketrans("HA", "AH"))
        return series(round(delta, 5), self.home, venue[wa + wb:], need - wa, need - wb), src

    # ---- chance of every team winning every round ----
    def reach(self):
        out = [dict() for _ in self.L.rounds]
        blocks = [{t: 1.0} if t else {} for t in self.field]
        r = 0
        while len(blocks) > 1:
            if self.L.reseed and r == 1:
                blocks = [self._reseeded(blocks[i:i + 4], out) for i in range(0, len(blocks), 4)]
                r = 3
                continue
            nxt = []
            for i in range(0, len(blocks), 2):
                A, B = blocks[i], blocks[i + 1]
                if not A or not B:
                    w = dict(A or B)
                else:
                    w = dict.fromkeys([*A, *B], 0.0)
                    for a, pa in A.items():
                        for b, pb in B.items():
                            q = self.p(r, a, b)[0]
                            w[a] += pa * pb * q
                            w[b] += pa * pb * (1 - q)
                out[r].update(w)
                nxt.append(w)
            blocks, r = nxt, r + 1
        return out

    def _pairs(self, teams):
        t = sorted(teams, key=lambda x: self.seed[x][1])
        return (t[0], t[3]), (t[1], t[2])

    def _reseeded(self, blocks, out):
        """Best seed left plays worst seed left, so the next two rounds
        depend on who survived: walk every combination."""
        champ = {}
        for combo in product(*(b.items() for b in blocks)):
            w = math.prod(x[1] for x in combo)
            g1, g2 = self._pairs([x[0] for x in combo])
            q1, q2 = self.p(1, *g1)[0], self.p(1, *g2)[0]
            for x, px in ((g1[0], q1), (g1[1], 1 - q1)):
                out[1][x] = out[1].get(x, 0) + w * px
                for y, py in ((g2[0], q2), (g2[1], 1 - q2)):
                    q = self.p(2, x, y)[0]
                    champ[x] = champ.get(x, 0) + w * px * py * q
                    champ[y] = champ.get(y, 0) + w * px * py * (1 - q)
            for y, py in ((g2[0], q2), (g2[1], 1 - q2)):
                out[1][y] = out[1].get(y, 0) + w * py
        out[2].update(champ)
        return champ

    # ---- the user's picks ----
    def walk(self, picks, choose=None):
        """Resolve picks into matchups, dropping any pick whose team is no
        longer in that game. `choose(r, a, b)` fills open games.
        -> games[r][i] = {a, b, pick, bye?}"""
        L, games = self.L, []
        alive = list(self.field)
        for r in range(len(L.rounds)):
            k = len(alive) // 2
            row = picks[r] if r < len(picks) and isinstance(picks[r], list) else []
            row = [(row[i] if i < len(row) else None) for i in range(k)]
            if L.reseed and r == 1:
                pairs = []
                for i in range(0, len(alive), 4):
                    four = alive[i:i + 4]
                    if all(four):
                        pairs += self._pairs(four)
                        pool = row[i // 2:i // 2 + 2]   # a pick follows its team
                        for j, g in enumerate(pairs[-2:]):
                            mine = [t for t in g if t in pool]
                            row[i // 2 + j] = mine[0] if len(mine) == 1 else None
                    else:
                        pairs += [(four[0], None), (None, None)]
            else:
                pairs = [(alive[2 * i], alive[2 * i + 1]) for i in range(k)]
            out = []
            for i, (a, b) in enumerate(pairs):
                if r == 0 and (L.slots[2 * i] is None or L.slots[2 * i + 1] is None):
                    out.append({"a": a, "b": b, "pick": a or b, "bye": True})
                    continue
                pick = row[i] if a and b and row[i] in (a, b) else None
                if choose and a and b and not pick:
                    pick = choose(r, a, b)
                out.append({"a": a, "b": b, "pick": pick})
            games.append(out)
            alive = [g["pick"] for g in out]
        return games

    def autofill(self, picks, mode, rng=random):
        def choose(r, a, b):
            q = self.p(r, a, b)[0]
            return a if (q >= 0.5 if mode == "favorites" else rng.random() < q) else b
        return [[None if g.get("bye") else g["pick"] for g in row]
                for row in self.walk(picks, choose)]

    def price(self, picks):
        reach, games = self.reach(), self.walk(picks)
        log_p, made, total, ev, earned = 0.0, 0, 0, 0.0, 0
        for r, row in enumerate(games):
            for g in row:
                if g.get("bye"):
                    continue
                total += 1
                if g["a"] and g["b"]:
                    q, g["src"] = self.p(r, g["a"], g["b"])
                    g["pa"], g["pb"] = q, 1 - q
                    g["oa"], g["ob"] = american(q), american(1 - q)
                if g["pick"]:
                    made += 1
                    q = g["pa"] if g["pick"] == g["a"] else g["pb"]
                    log_p += math.log(q) if q > 0 else -math.inf
                    ev += POINTS[r] * reach[r].get(g["pick"], 0)
                    g["reach"] = reach[r].get(g["pick"], 0)
                    if g["src"] == "result":
                        g["hit"] = q == 1
                        earned += POINTS[r] if q == 1 else 0
        prob = math.exp(log_p) if made else None
        return {"games": games, "prob": prob, "american": american(prob),
                "picked": made, "total": total, "expected_points": ev, "points": earned,
                "max_points": sum(POINTS[r] * sum(not g.get("bye") for g in row)
                                  for r, row in enumerate(games)),
                "champion": games[-1][0]["pick"],
                "reach": {t: [x.get(t, 0) for x in reach] for t in self.field if t}}


def fair(q, total):
    """Take the margin out of prices that should add up to `total`: the same
    shift in log-odds for everyone, so longshots give up more than favourites."""
    sure = {t: p for t, p in q.items() if p >= 0.995 or p <= 0}
    rest = {t: logit(p) for t, p in q.items() if t not in sure}
    need = total - sum(1 for p in sure.values() if p > 0)
    if not rest or not 0 < need < len(rest):
        return dict(q)
    lo, hi = -10.0, 10.0
    for _ in range(50):
        mid = (lo + hi) / 2
        if sum(expit(x + mid) for x in rest.values()) > need:
            hi = mid
        else:
            lo = mid
    return {t: (1.0 if sure[t] > 0 else 0.0) if t in sure else expit(rest[t] + lo) for t in q}


def fit(layout, field, targets, home=0.0, ml=None, results=None, rounds=1500, tol=0.001):
    """Strengths that make `layout` reproduce the futures.

    targets: {round index: {team: P(wins that round)}}; the last round is the
    title and is required, where a zero means eliminated. Every market pulls at
    once, trusted in proportion to how far its price is from 0 or 1.
    Returns (strengths, worst title miss, targets as fitted).
    """
    last = len(layout.rounds) - 1
    live = [t for t in field if t and targets[last].get(t, 0) > 0]
    side = {t: layout.slots[i][0] for i, t in enumerate(field) if t}
    T = {}
    for r, q in targets.items():
        q = {t: q[t] for t in live if t in q}
        if len(q) < 0.6 * len(live):
            continue                        # too patchy to say anything
        games = layout.n >> (r + 1)
        if len(layout.sections) == 2 and r < last:
            groups = [({t: p for t, p in q.items() if side[t] == s}, games / 2) for s in layout.sections]
        else:
            groups = [(q, games)]
        T[r] = {}
        for g, total in groups:
            full = all(t in g for t in live if len(groups) == 1 or side[t] in {side[x] for x in g})
            T[r].update(fair(g, total) if full else g)
    k = len(layout.rounds)
    s = {t: logit(max(T[last][t], 2e-4)) / k for t in live}
    low = min(s.values()) - 1
    s.update({t: low for t in field if t and t not in s})
    # a first-round moneyline fixes that game, so strength can't answer for it
    fixed = {t for pair in (ml or {}) for t in pair} if layout.rounds[0]["best_of"] == 1 else set()
    fixed |= {t for i, t in enumerate(field) if t and layout.slots[i ^ 1] is None}
    for _ in range(rounds):
        reach = Pricer(layout, field, s, home, ml, results).reach()
        step = 0.0
        for t in live:
            g = w = 0.0
            for r, q in T.items():
                if t not in q or (r == 0 and t in fixed) or not 0 < q[t] < 1:
                    continue
                want = max(q[t], 2e-4)
                wr = want * (1 - want) / (want * (1 - want) + 0.01) * (2 if r == last else 1)
                g += wr * (logit(want) - logit(reach[r].get(t, 0)))
                w += wr
            if not w:
                continue
            d = max(-0.5, min(0.5, 0.35 * g / w / math.sqrt(k)))
            s[t] = max(-12.0, min(12.0, s[t] + d))
            step = max(step, abs(d))
        mean = sum(s[t] for t in live) / len(live)
        for t in s:
            s[t] -= mean
        if step < tol:
            break
    reach = Pricer(layout, field, s, home, ml, results).reach()
    return s, max(abs(T[last][t] - reach[last].get(t, 0)) for t in live), T


def line_up(strength, title):
    """Least-squares strength ~ logit(title), to place teams that were not in
    the fitted field on the same scale."""
    pts = [(logit(title[t]), strength[t]) for t in strength if title.get(t, 0) > 0]
    mx, my = (sum(c) / len(pts) for c in zip(*pts))
    var = sum((x - mx) ** 2 for x, _ in pts)
    b = sum((x - mx) * (y - my) for x, y in pts) / var if var else 0.0
    return lambda q: my + b * (logit(q) - mx)
