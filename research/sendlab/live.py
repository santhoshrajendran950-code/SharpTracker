#!/usr/bin/env python3
"""Send lab step 4: build the live play tables (PREREG 'live'). Output live.pkl:
  sends  one row per emailed play (first email), graded at the first price after the email
  sig    one row per logged pre-game signal (first log)
  seen   one row per pool wallet position the sweep saw 60+ min before kickoff, at the T-60 price
"""
import bisect, json, os
import numpy as np, pandas as pd
import lab as L
from fetch import ts, LIVE
from lab import OUT

HOLD0 = pd.Timestamp("2026-11-04", tz="America/New_York").timestamp()


class Book:
    def __init__(s):
        s.px = {k: ([x[0] for x in v], [x[1] for x in v]) for k, v in json.load(open(f"{OUT}/prices.json")).items() if v}
        s.m = {}
        for slug, e in json.load(open(f"{OUT}/events.json")).items():
            base = slug.removesuffix("-more-markets")
            for m in e["markets"]:
                if len(m["o"]) == len(m["t"]) == 2 and (m["k"] or e["start"]):
                    s.m.setdefault((base, m["q"]), m | {"k": ts(m["k"] or e["start"])})

    def get(s, slug, mkt, side):
        m = s.m.get((slug, (mkt or "").strip()))
        if not m or side not in m["o"] or m["t"][0] not in s.px:
            return None
        i = m["o"].index(side); t, p = s.px[m["t"][0]]
        won = None if not m["p"] or max(m["p"]) < .9 else m["p"][i] >= .9
        return dict(ko=m["k"], won=won, t=t, p=p, flip=i == 1)


def step(b):               # bar length; older games only have 30- or 60-minute bars
    return min((y - x for x, y in zip(b["t"], b["t"][1:])), default=300)


def after(b, t):
    """First bar from t on that finished before the start: what a reader acting on the email got.
    With coarse bars there may be none, then the last bar finished before the start, if it is recent.
    (Never a bar that runs past the start: those hold in-play prices, or the result.)"""
    i, d = bisect.bisect_left(b["t"], t), step(b)
    if i < len(b["t"]) and b["t"][i] - t < 3600 and b["t"][i] + d <= b["ko"]:
        return val(b, i)
    i = bisect.bisect_right(b["t"], b["ko"] - d) - 1
    return val(b, i) if i >= 0 and t - b["t"][i] < 2 * d + 300 else np.nan


def before(b, t):          # last bar finished by t
    i = bisect.bisect_right(b["t"], t - step(b)) - 1
    return val(b, i) if i >= 0 else np.nan


def val(b, i):
    return 1 - b["p"][i] if b["flip"] else b["p"][i]


def grade(D, bk, tcol):
    """Adds kickoff, result, price when acted on, T-60 price, close."""
    out = []
    for slug, mkt, side, t in zip(D.slug, D.market, D.side, D[tcol]):
        b = bk.get(slug, mkt, side)
        if not b or b["won"] is None:
            out.append((np.nan,) * 7); continue
        t = b["ko"] - 3600 if np.isnan(t) else t
        d = step(b); lows = [val(b, i) for i in range(len(b["t"])) if t <= b["t"][i] <= b["ko"] - d]
        out.append((b["ko"], float(b["won"]), after(b, t) if t < b["ko"] else np.nan, before(b, b["ko"] - 3600),
                    before(b, b["ko"]), after(b, t + 1800) if t + 1800 < b["ko"] else np.nan, min(lows) if lows else np.nan))
    X = pd.DataFrame(out, columns="kickoff_ts won now t60 close now30 low".split(), index=D.index)
    D = pd.concat([D.drop(columns=[c for c in X if c in D]), X], axis=1)
    D["y"] = np.where(D.won.isna() | D.now.isna(), np.nan, L.pl(D.now, D.won == 1)); D["fclv"] = (D.close - D.now) * 100
    return L.add_lean(D)


def main():
    bk = Book()
    sig = pd.DataFrame(json.loads(l) for l in open(f"{LIVE}/signals.jsonl"))
    sig["t"] = sig.logged.map(ts)
    sl = sig.drop_duplicates(["slug", "game", "market", "side"]).assign(st=lambda d: d.start.map(ts))
    by = {k: list(zip(g.slug, g.st)) for k, g in sl.groupby(["game", "market", "side"])}
    sends = pd.DataFrame(json.load(open(f"{OUT}/sends.json")))
    def slug(r):
        c = [(abs(st - r.t - r.lead_min * 60), s) for s, st in by.get((r.game, r.market, r.side), [])]
        return min(c)[1] if c and min(c)[0] < 6 * 3600 else None
    sends["slug"] = [slug(r) for r in sends.itertuples()]
    print("emailed plays with a matched game:", sends.slug.notna().sum(), "of", len(sends))
    sends = grade(sends[sends.slug.notna()].reset_index(drop=True), bk, "t")
    print("graded with a price at send:", sends.y.notna().sum(), "| started before the email:", (sends.t >= sends.kickoff_ts).sum(),
          "| no result or price:", sends.y.isna().sum())
    sig = grade(sig.sort_values("t").drop_duplicates(["slug", "market", "side", "user"]).reset_index(drop=True), bk, "t")
    seen = [k.split("|", 3) + [ts(v) if v[:4] != "1970" else 0] for k, v in json.load(open(f"{LIVE}/shadow-seen.json")).items()]
    seen = pd.DataFrame(seen, columns="wallet slug market side t".split())
    seen["act"] = np.nan
    seen = grade(seen, bk, "act")
    seen["first_px"] = [after(b, t) if t and (b := bk.get(a, m, s)) else np.nan for a, m, s, t in zip(seen.slug, seen.market, seen.side, seen.t)]
    print("pool positions seen:", len(seen), "graded:", seen.y.notna().sum(), "seen by T-60:", (seen.y.notna() & (seen.t <= seen.kickoff_ts - 3600)).sum())
    pd.to_pickle(dict(sends=sends, sig=sig, seen=seen), f"{OUT}/live.pkl")


if __name__ == "__main__":
    main()
