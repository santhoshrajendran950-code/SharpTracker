#!/usr/bin/env python3
"""
The live big-board and pick rules, replayed on research rows.

Why this exists (2026-12-18, rules audit D1-D14). Every experiment so far
measured its own hand-rolled rule on top of a FROZEN copy of check.py taken
2026-09-23. That copy has no thin/cold gate, treats a hedge anywhere in a game
as a hedge on every leg, counts sides per exact market, and trusts a career
median at 10 rows. None of that is what publishes, so EXP-034's +8.78% did not
describe the rule the pick job actually runs.

This module does not re-implement the live rules. It IMPORTS them from the live
code (check.py, picks.py, units.py, linemove.py, bigboard.py) and runs the same
steps, in the same order, that bigboard.py --pre and picks.scan() run on a
sweep:

    sweep rows -> per-market hedge, stack (check.sides_agree / two_sided_markets)
               -> thin / cold (check.annotate_record's bars, from a 30-day prior)
               -> career median (wallethist's bar: >= 20 wagers, median >= $250)
               -> conviction (check.conviction)
               -> consensus / opposed on the lean (check.mark_consensus)
               -> X-gate (check.mark_xgate)
               -> line-move tier (linemove.tier)
               -> slate: live tags' leagues only, NCAAB Power 4 (check.keep_event)
               -> board = check.passes()            (what the board shows)
               -> email = conv >= 65, uncontested, NBA one per game
               -> pick  = picks.qualifies() steps, then picks.scan()'s
                          one-per-game-per-family and the rest-tier daily cap

So when the live rule changes, the replay changes with it, and every result
stamps the hash of the live files it was measured against.

Where to find the live code. NL_LIVE if set, else ~/.nightly-line, else the
repo's production/ folder (so it also runs from a checkout). The research lib/
has its own frozen check.py and units.py under the SAME module names, so the
live modules are loaded in isolation and never replace the frozen ones that
bt_score.py and btlib.py import.

What a T-60 research row cannot reproduce (each is reported, never hidden):

  thin/cold   needs last-30-day P/L and volume. Research priors are 90 days of
              realised P/L before the WINDOW start. hist_prior.py now also
              writes `m30` (the last 30 of those days) and can backfill it into
              an existing prior.json. Rows without it are counted as
              thin_unknown; strict=True fails them closed like the live gate.
  lifetime    live P/L and hold are the leaderboard's lifetime marks; research
              uses the 90-day realised prior. Same bars, different denominator.
  book price  live picks need a bettable book price and publish it. Research
              grades at the T-60 market price plus VIG, the price a follower
              could have had (D11). The sharp's own entry is reference only.
  size        units.recommend() reads the live pick ledger (s7b). While it has
              under 200 graded picks every conv >= 65 row gets 1u, so research
              treats every pick as 1u and never as "no size".
  timing      one snapshot at kickoff - 60 min (D10). Money placed in the final
              hour is on the live board but not here.
  pool        research windows find wallets from that window's trades, not the
              live ~1,080-wallet leaderboard pool (D12).
  price rule  if picks.PRICE_WINDOW is ever switched back on, the replay uses
              the base window without form.py's per-trader overrides.
"""
import hashlib
import importlib
import os
import statistics
import sys
from collections import defaultdict
from datetime import datetime, timezone, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_PRODUCTION = os.path.normpath(os.path.join(HERE, "..", "..", "production"))

VIG = 0.015                   # same 1.5 pts every research grader uses
CAREER_MIN_N = 20             # wallethist.MIN_N (read live when available)
CAREER_MIN_MEDIAN = 250.0     # wallethist.MIN_MEDIAN
DAY_TZ = timezone(timedelta(hours=-5))   # picks bucket the daily cap by local (ET) date

# Modules that exist in BOTH research/lib and the live folder, or that the live
# modules import. They are swapped out of sys.modules while the live copies load.
_LIVE_NAMES = ("pace", "dataapi", "check", "linemove", "units", "bigboard", "picks",
               "settle", "form", "anon", "postplays", "books", "oddskey", "exkeys",
               "novig", "prophetx", "wallethist", "histsize", "pickclv", "clv")


def live_dir():
    for d in (os.environ.get("NL_LIVE"), os.path.expanduser("~/.nightly-line"), REPO_PRODUCTION):
        if d and os.path.exists(os.path.join(d, "check.py")) and os.path.exists(os.path.join(d, "picks.py")):
            return d
    raise RuntimeError("live code not found: set NL_LIVE to the folder holding check.py and picks.py")


class Live:
    """The live modules, loaded once, without disturbing research's frozen ones."""
    _inst = None

    def __init__(self, d):
        self.dir = d
        saved = {n: sys.modules.pop(n) for n in _LIVE_NAMES if n in sys.modules}
        sys.path.insert(0, d)
        try:
            self.check = importlib.import_module("check")
            self.units = importlib.import_module("units")
            self.linemove = importlib.import_module("linemove")
            self.bigboard = importlib.import_module("bigboard")
            self.picks = importlib.import_module("picks")
            try:
                wh = importlib.import_module("wallethist")
                self.career_n, self.career_median = wh.MIN_N, wh.MIN_MEDIAN
            except Exception:
                self.career_n, self.career_median = CAREER_MIN_N, CAREER_MIN_MEDIAN
        finally:
            sys.path.remove(d)
            for n in _LIVE_NAMES:
                m = sys.modules.get(n)
                if m is not None and os.path.dirname(os.path.abspath(getattr(m, "__file__", "") or "")) == os.path.abspath(d):
                    del sys.modules[n]
            sys.modules.update(saved)
        self.hashes = {}
        for f in ("check.py", "picks.py", "units.py", "linemove.py", "bigboard.py", "linemove_v5.json"):
            p = os.path.join(d, f)
            if os.path.exists(p):
                self.hashes[f] = hashlib.sha256(open(p, "rb").read()).hexdigest()[:12]

    @classmethod
    def get(cls):
        if cls._inst is None:
            cls._inst = cls(live_dir())
        return cls._inst


# ---------------------------------------------------------------- annotation

def _median(xs):
    return statistics.median(xs) if xs else None


def add_career(rows, min_n, min_median):
    """vs_hist / hist_ok, point in time. Live wallethist keeps every stake a
    wallet has placed (seeded from these same T-60 rows) and trusts the median at
    >= 20 wagers and >= $250. Here only STRICTLY EARLIER rows count, so nothing
    looks ahead. Same (wallet, slug, asset, t_ts) dedupe as wallethist.build()."""
    by_w = defaultdict(list)
    for r in rows:
        by_w[r.get("wallet")].append(r)
    for rs in by_w.values():
        rs.sort(key=lambda x: x.get("t_ts") or 0)
        hist, i = [], 0
        while i < len(rs):
            j = i
            t = rs[i].get("t_ts") or 0
            while j < len(rs) and (rs[j].get("t_ts") or 0) == t:
                j += 1
            med = _median(hist) if len(hist) >= min_n else None
            for r in rs[i:j]:
                stake = r.get("stake") or 0
                r["hist_n"] = len(hist)
                r["hist_median"] = med
                r["hist_ok"] = bool(med is not None and med >= min_median)
                r["vs_hist"] = (stake / med) if med else None
            seen = set()
            for r in rs[i:j]:
                k = (r.get("slug"), r.get("asset"))
                if k not in seen and (r.get("stake") or 0) > 0:
                    seen.add(k)
                    hist.append(r.get("stake") or 0)
            i = j
    return rows


def add_record(rows, live, priors=None, strict=False):
    """thin / cold with live's bars. `priors` maps wallet -> prior.json entry; a
    row's own `m30_pnl` / `m30_vol` win if present. No 30-day figure means
    thin_unknown: not applied unless strict, where it fails closed."""
    C = live.check
    for r in rows:
        mp, mv = r.get("m30_pnl"), r.get("m30_vol")
        if mp is None and priors is not None:
            m30 = (priors.get(r.get("wallet")) or {}).get("m30") or {}
            mp, mv = m30.get("pnl"), m30.get("vol")
        if mp is None or mv is None:
            r["thin_unknown"] = True
            r["thin"] = bool(strict)
            r["cold"] = False
            r["month_hold"] = None
            continue
        r["thin_unknown"] = False
        r["month_pnl"], r["month_vol"] = mp, mv
        r["month_hold"] = (mp / mv * 100) if mv else None
        if hasattr(C, "MIN_MONTH_PNL"):        # live since 2026-11-05: bars on the last 30 days
            r["thin"] = mp < C.MIN_MONTH_PNL or mv < C.MIN_MONTH_VOL
        else:                                    # 2026-10-14 rule: bars earned BEFORE them
            r["thin"] = ((r.get("pnl") or 0) - mp < C.MIN_PRIOR_PNL
                         or (r.get("prior_vol") or r.get("vol") or 0) - mv < C.MIN_PRIOR_VOL)
        r["cold"] = bool(mv >= C.FORM_MIN_VOL and r["month_hold"] is not None
                         and r["month_hold"] < C.FORM_MAX_LOSS)
    return rows


def annotate(rows, live=None, priors=None, strict_thin=False):
    """Stamp every research row exactly as a live sweep stamps its hits."""
    L = live or Live.get()
    C = L.check
    for r in rows:
        # research carries 90-day priors; the live gate reads hold / pnl
        if r.get("prior_hold") is not None:
            r["hold"] = r["prior_hold"]
        if r.get("prior_pnl") is not None:
            r["pnl"] = r["prior_pnl"]
        if r.get("now") is not None:
            r["decided"] = r["now"] >= C.DECIDED_PX or r["now"] <= (1 - C.DECIDED_PX)
    groups = defaultdict(list)
    for r in rows:
        groups[(r.get("wallet"), r.get("slug"), r.get("t_ts"))].append(r)
    for mem in groups.values():                     # bigboard.py, verbatim logic
        anyd = any(m.get("dog") for m in mem)
        tot = sum(m.get("stake") or 0 for m in mem)
        agree = C.sides_agree(mem)
        book = C.two_sided_markets(mem)
        for m in mem:
            m["stack"] = len({x["market"] for x in mem}) if agree else 1
            m["stack_stake"] = tot if agree else m["stake"]
            m["stack_dog"] = anyd if agree else m.get("dog")
            m["hedged"] = not agree
            m["two_sided"] = m["market"] in book
    add_record(rows, L, priors, strict_thin)
    add_career(rows, L.career_n, L.career_median)
    for r in rows:
        r["conv"] = C.conviction(r)
    C.mark_consensus(rows)
    C.mark_xgate(rows)
    leagues = live_leagues(L)
    for r in rows:
        r["move_tier"], r["move"] = L.linemove.tier(r)
        r["slate"] = in_slate(r, L, leagues)
        r["board"] = bool(r["slate"] and C.passes(r))
    return rows


def live_leagues(L):
    C = L.check
    out = {C.league_for(t, "") for t in C.TAGS} | {"ATP", "WTA"}
    return out


def in_slate(r, L, leagues=None):
    """Would the live slate have carried this game at all? Only the live tags'
    leagues, and (live since 2026-11-17) NCAAB games with a Power 4 side.
    Career medians still count wagers on games the slate skips, as wallethist
    does, because they are annotated before this filter is read."""
    lg = (r.get("league") or "").upper()
    if lg not in (leagues or live_leagues(L)):
        return False
    keep = getattr(L.check, "keep_event", None)
    return bool(keep(lg, r.get("game"))) if keep else True


# ---------------------------------------------------------------- the gates

WATERFALL = ("not on the board (check.passes)", "below 70", "period market", "contested",
             "x-gate", "line not moving toward", "outside price window", "no size",
             "tiny for him", "few open positions", "median is noise",
             "same game, already have a call", "rest-tier cap for the day", "PICKS")

def pick_reason(h, live=None, linemove_gate=None):
    """picks.qualifies(), step for step, on an annotated row. '' = qualifies.
    linemove_gate=None follows the live flag; True/False forces it (D7 column)."""
    L = live or Live.get()
    P, U, C = L.picks, L.units, L.check
    lm = P.LINEMOVE_GATE if linemove_gate is None else linemove_gate
    if (h.get("conv") or 0) < P.MIN_CONV:
        return "below 70" if P.MIN_CONV == 70 else f"below {P.MIN_CONV:.0f}"
    if L.bigboard.period(h.get("market")):
        return "period market"
    if P.contested(h):
        return "contested"
    if C.XGATE and not h.get("xg_ok"):
        return "x-gate"
    if lm and h.get("move_tier") in ("away", "flat"):
        return "line not moving toward"
    e = h.get("entry") or 0
    if P.PRICE_WINDOW and (0 < e < P.PICK_MIN_ENTRY or e > P.PICK_MAX_ENTRY):
        return "outside price window"
    if (h.get("conv") or 0) < U.MIN_CONV:
        return "no size"
    vt = h.get("vs_typical")
    if vt and vt < U.TINY_FOR_HIM and (h.get("n_open") or 0) >= U.TRUST_POSITIONS \
            and (h.get("typical") or 0) >= U.TRUST_TYPICAL:
        return "tiny for him"
    if (h.get("n_open") or 0) < U.MIN_POSITIONS:
        return "few open positions"
    if (h.get("typical") or 0) < U.MIN_TYPICAL:
        return "median is noise"
    return ""


def _day(h):
    ts = h.get("kickoff_ts") or h.get("t_ts") or 0
    return datetime.fromtimestamp(ts, DAY_TZ).date().isoformat()


def _family(h):
    return "total" if h.get("side") in ("Over", "Under") else "side"


def picks(rows, live=None, linemove_gate=None, pregame=True):
    """The plays the pick job would have published. Rows must be annotated.
    -> (plays, waterfall). The waterfall counts board rows removed at each step,
    in live order, so the effect of every gate is visible."""
    L = live or Live.get()
    P, U = L.picks, L.units
    wf = {k: 0 for k in WATERFALL}
    cand = []
    for h in sorted(rows, key=lambda r: -(r.get("conv") or 0)):
        if pregame and (h.get("t_ts") or 0) >= (h.get("kickoff_ts") or 0):
            continue
        if not h.get("board"):
            wf["not on the board (check.passes)"] += 1
            continue
        why = pick_reason(h, L, linemove_gate)
        if why:
            wf[why if why in wf else "below 70"] += 1
            continue
        cand.append(h)
    out, fam_seen, rest_n = [], set(), defaultdict(int)
    for h in cand:                                   # picks.scan(), in conv order
        k = (h["slug"], _family(h))
        if k in fam_seen:
            wf["same game, already have a call"] += 1
            continue
        core = U.is_core(h)
        d = _day(h)
        if not core:
            if rest_n[d] >= P.MAX_REST_PER_DAY:
                wf["rest-tier cap for the day"] += 1
                continue
            rest_n[d] += 1
        fam_seen.add(k)
        out.append(dict(h, tier="core" if core else "rest", date=d))
    wf["PICKS"] = len(out)
    return out, wf


def emails(rows, live=None, pregame=True):
    """The Sharp Alert set: board rows scoring at the alert bar, uncontested, with
    NBA held to one play per game (check.nba_one_per_game, stateless here)."""
    L = live or Live.get()
    C, U = L.check, L.units
    good = [h for h in rows if h.get("board") and (h.get("conv") or 0) >= U.MIN_CONV
            and (h.get("opposed") or 0) < 1
            and (not pregame or (h.get("t_ts") or 0) < (h.get("kickoff_ts") or 0))]
    if hasattr(C, "nba_one_per_game"):
        good, _, _ = C.nba_one_per_game(good, lock=False)
    return good


# ---------------------------------------------------------------- grading

def flat(h, at="follower"):
    """Flat 1u result. follower = T-60 market price + VIG (the standard, D11);
    entry = the sharp's own fill + VIG (reference only, optimistic)."""
    px = h.get("now") if at == "follower" else h.get("entry")
    if not px or px <= 0:
        return None
    if h.get("won") is None:
        return None
    return (1.0 / min(px + VIG, 0.999) - 1.0) if h.get("won") else -1.0


def summary(plays, at="follower"):
    fs = [f for f in (flat(p, at) for p in plays) if f is not None]
    if not fs:
        return {"n": 0}
    cl = [p.get("clv_entry") for p in plays if p.get("clv_entry") is not None]
    days = {p.get("date") or _day(p) for p in plays}
    lo, hi = boot(plays, at)
    return {"lo": lo, "hi": hi, "n": len(fs), "games": len({p["slug"] for p in plays}),
            "won": sum(1 for p in plays if p.get("won")),
            "roi": sum(fs) / len(fs) * 100,
            "signal_clv": (sum(cl) / len(cl) * 100) if cl else None,
            "per_day": len(fs) / max(len(days), 1)}


def boot(plays, at="follower", n=2000, seed=11):
    """90% CI on flat ROI, resampling GAMES (plays in one game move together)."""
    import random
    by = defaultdict(list)
    for p in plays:
        f = flat(p, at)
        if f is not None:
            by[p["slug"]].append(f)
    ks = list(by)
    if len(ks) < 10:
        return None, None
    rng, o = random.Random(seed), []
    for _ in range(n):
        s = []
        for _ in range(len(ks)):
            s += by[rng.choice(ks)]
        o.append(sum(s) / len(s) * 100)
    o.sort()
    return o[int(n * .05)], o[int(n * .95)]


def coverage(rows):
    """How much of the live rule the corpus could actually apply."""
    b = [r for r in rows if r.get("board")]
    return {"rows": len(rows), "board": len(b),
            "off_slate": sum(1 for r in rows if r.get("slate") is False),
            "thin_unknown": sum(1 for r in rows if r.get("thin_unknown")),
            "board_thin_unknown": sum(1 for r in b if r.get("thin_unknown")),
            "career_trusted": sum(1 for r in rows if r.get("hist_ok"))}
