#!/usr/bin/env python3
"""Send lab: try to break P1/P2. Is the value real, or the margin-removal method, thin
exchange quotes, or a shared bias between the fair price and the close?"""
import glob, json, os, re
import numpy as np, pandas as pd
import lab as L
from lab import OUT
from prices import SPLIT

BOOKS = ["DK", "FD", "FAN", "MGM", "CZR", "BR"]; EX = ["NOVIG", "PX", "PM", "KAL"]
norm = lambda s: re.sub(r"[^a-z ]", "", (s or "").lower().replace("state", "st")).strip()


def same(short, full):
    a, b = norm(short), norm(full)
    return bool(a) and (b.startswith(a + " ") or b.endswith(" " + a) or a == b)


def settle(P):
    ev = {}
    for slug, e in json.load(open(f"{OUT}/events.json")).items():
        x = slug.split("-")[0]
        if x in ("nfl", "mlb", "cfb") and re.search(r"\d{4}-\d\d-\d\d$", slug):
            ev.setdefault((x, slug[-10:]), []).append(e["markets"])
    out = []
    for r in P.itertuples():
        d = str(pd.Timestamp(r.start, unit="s", tz="UTC").tz_convert("America/New_York").date()); won = np.nan
        for ms in ev.get((r.sport, d), []):
            ml = next((m for m in ms if len(m["o"]) == 2 and " vs. " in m["q"] and ":" not in m["q"] and not m["q"].startswith("Will")), None)
            if not ml or not ml["p"] or max(ml["p"]) < .9:
                continue
            h = [i for i, o in enumerate(ml["o"]) if same(o, r.home)]; a = [i for i, o in enumerate(ml["o"]) if same(o, r.away)]
            if len(h) != 1 or len(a) != 1 or h == a:
                continue
            if r.mkt == "h2h":
                hw = ml["p"][h[0]] >= .9; won = hw if r.side == 1 else not hw
            else:
                lo, hi = -1e9, 1e9                      # bounds on home margin / total from the resolved ladder
                for m in ms:
                    if not m["p"] or max(m["p"]) < .9 or len(m["o"]) != 2 or re.match(r"^\d[HQ]|1st|First", m["q"]):
                        continue
                    i = 0 if m["p"][0] >= .9 else 1
                    if r.mkt == "totals" and (g := re.search(r": O/U (\d+\.5)$", m["q"])) and m["q"].startswith(ml["q"]):
                        x = float(g[1]); lo, hi = (max(lo, x), hi) if m["o"][i] == "Over" else (lo, min(hi, x))
                    g = re.match(r"^Spread: (.+) \((-?\d+\.5)\)$", m["q"])
                    if r.mkt == "spreads" and g:
                        t, x = g[1], -float(g[2]); cov = m["o"][i] == t      # t wins by > x if covered
                        if t == ml["o"][h[0]]:
                            lo, hi = (max(lo, x), hi) if cov else (lo, min(hi, x))
                        else:
                            lo, hi = (lo, min(hi, -x)) if cov else (max(lo, -x), hi)
                need = r.line if r.mkt == "totals" else -r.line
                first = True if lo >= need else False if hi <= need else None
                if first is not None:
                    won = first if r.side == 1 else not first
            break
        out.append(won)
    return np.array(out, float)


if __name__ == "__main__":
    P1, P2, M = pd.read_pickle(f"{OUT}/price_rules.pkl")
    g = ["gid", "mkt", "line"]
    M = M[M.start - M.t <= 5400]; M = M[M.t == M.groupby(g).t.transform("max")]
    # probit/power margin removal: shifts margin toward longshots, unlike the proportional method
    a, b = M.q1.to_numpy(), M.q2.to_numpy(); lo, hi = np.full(len(M), .5), np.full(len(M), 3.)
    for _ in range(40):
        k = (lo + hi) / 2; s = a ** k + b ** k; lo = np.where(s > 1, k, lo); hi = np.where(s > 1, hi, k)
    M["pw"] = a ** k
    refs = {"all books, proportional": M.assign(v=M.q1 / M.over).groupby(g).v.median(), "all books, power method": M.groupby(g).pw.median(),
            "exchanges + prediction markets only": M[M.book.isin(EX)].groupby(g).f1.median(),
            "sportsbooks only, power method": M[M.book.isin(BOOKS)].groupby(g).pw.median()}
    for nm, P in (("P1", P1), ("P2", P2)):
        P = P[P.start - P.t > 5400].copy(); P["slug"] = P.gid; P["won"] = settle(P)
        print(f"\n{nm}: {len(P)} plays; result known for {np.isfinite(P.won).sum()}")
        for k, r in refs.items():
            c = r.reindex(pd.MultiIndex.from_frame(P[g])).to_numpy(); x = P.assign(c=np.where(P.side == 1, c, 1 - c)).dropna(subset=["c"]); x["y"] = x.c / x.q - 1
            bt = L.boot(x) * 100; print(f"  value vs close, {k:38}{len(x):5}  {x.y.mean()*100:+.2f}% [{np.percentile(bt,5):+.2f}, {np.percentile(bt,95):+.2f}] median {x.y.median()*100:+.2f}%")
        P["pb"] = pd.cut(P.q, [0, .15, .35, .65, 1]); pw = refs["all books, power method"].reindex(pd.MultiIndex.from_frame(P[g])).to_numpy()
        P["yc"] = np.where(P.side == 1, pw, 1 - pw) / P.q - 1; P["y"] = np.where(P.won.isna(), np.nan, np.where(P.won == 1, 1 / P.q - 1, -1.))
        for b_, x in P.groupby("pb", observed=True):
            r = x.dropna(subset=["y"]); bt = L.boot(r) * 100
            print(f"  price {str(b_):14}{len(x):5} plays  value (power) {x.yc.mean()*100:+.2f}%   result ROI {r.y.mean()*100:+6.1f}% [{np.percentile(bt,5):+.1f}, {np.percentile(bt,95):+.1f}] on {len(r)}, won {r.won.mean()*100:.1f}% vs {r.q.mean()*100:.1f}% needed")
        for bk, x in P.groupby("book"):
            if len(x) >= 20:
                print(f"  {bk:8}{len(x):5}  value (power) {x.yc.mean()*100:+.2f}%  median {x.yc.median()*100:+.2f}%  ROI {x.y.mean()*100:+.1f}% on {x.y.notna().sum()}")
    print("\nP1 by book group and half (power-method close)")
    P = P1[P1.start - P1.t > 5400].copy(); P["slug"] = P.gid
    c = refs["all books, power method"].reindex(pd.MultiIndex.from_frame(P[g])).to_numpy(); P["y"] = np.where(P.side == 1, c, 1 - c) / P.q - 1
    for nm, m in (("BetOpenly only", P.book == "OPENLY"), ("every other book", P.book != "OPENLY"), ("every other book, price .35-.65", (P.book != "OPENLY") & P.q.between(.35, .65))):
        for h, t in (("to Nov 3", P.t < SPLIT), ("Nov 4 on", P.t >= SPLIT)):
            x = P[m & t].dropna(subset=["y"]); b = L.boot(x) * 100
            print(f"  {nm:34}{h:10}{len(x):5} plays {x.gid.nunique():4} games  {x.y.mean()*100:+.2f}% [{np.percentile(b,5):+.2f}, {np.percentile(b,95):+.2f}]  beat close {(x.y>0).mean()*100:.0f}%")
