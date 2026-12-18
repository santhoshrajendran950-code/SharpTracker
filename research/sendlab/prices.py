#!/usr/bin/env python3
"""Send lab: PREREG addendum P1/P2, sending on price instead of on the bettor."""
import glob, os, sys
import numpy as np, pandas as pd
import lab as L
from lab import OUT

PROPORTIONAL = "--proportional" in sys.argv
REF = {"PM", "KAL"}; SPLIT = pd.Timestamp("2026-11-04", tz="America/New_York").timestamp()


def imp(a):
    a = np.asarray(a, float); return np.where(a > 0, 100 / (100 + a), -a / (100 - a))


def quotes():
    D = pd.concat([pd.read_json(f, lines=True, convert_dates=False) for f in sorted(glob.glob(os.path.expanduser("~/.nightly-line/lines/*.jsonl")))], ignore_index=True)
    D = D[D.t < D.start]
    D["q"] = imp(D.price)
    hm = D.name == D.home
    D["s"] = np.where(D.mkt == "totals", D.name.str.lower(), np.where(hm, "home", "away"))
    D["line"] = np.where(D.mkt == "h2h", 0., np.where(D.mkt == "totals", D.point, np.where(hm, D.point, -D.point.astype(float))))
    k = ["t", "sport", "gid", "start", "home", "away", "mkt", "line", "book"]
    return D, k


def two_way(D, k):
    D = D.drop_duplicates(k + ["s"]); first = D.s.isin(["home", "over"])
    M = D[first][k + ["q"]].merge(D[~first][k + ["q"]], on=k, suffixes=("1", "2"))
    M["over"] = M.q1 + M.q2; M = M[M.over.between(.97, 1.15)]
    # Margin removal by the power method. The proportional method (first run) leaves too much
    # probability on longshots, so low-margin exchanges look generous on them: it showed +5.7%
    # value, which vanished under this method and in the results. See prices_check.py.
    a, b = M.q1.to_numpy(), M.q2.to_numpy(); lo, hi = np.full(len(M), .5), np.full(len(M), 3.)
    for _ in range(40):
        e = (lo + hi) / 2; x = a ** e + b ** e; lo = np.where(x > 1, e, lo); hi = np.where(x > 1, hi, e)
    M["f1"] = M.q1 / M.over if PROPORTIONAL else a ** e
    return M


def fair(M):
    """Leave-one-out median of no-vig prices over books on the same line and poll."""
    g = ["t", "gid", "mkt", "line"]; M = M.sort_values(g).reset_index(drop=True)
    loo = np.full(len(M), np.nan); allm = np.full(len(M), np.nan)
    f = M.f1.to_numpy(); n = M.groupby(g, sort=False).size().to_numpy(); i = 0
    for c in n:
        if c >= 6:
            x = f[i:i + c]
            allm[i:i + c] = np.median(x)
            for j in range(c):
                loo[i + j] = np.median(np.delete(x, j))
        i += c
    M["loo"], M["cons"] = loo, allm
    return M


def main():
    D, k = quotes(); M = fair(two_way(D, k))
    last = M.dropna(subset=["cons"]).sort_values("t").drop_duplicates(["gid", "mkt", "line"], keep="last")
    last = last[last.start - last.t <= 5400].set_index(["gid", "mkt", "line"]).cons.rename("closefair")
    Q = M.dropna(subset=["loo"]); Q = Q[~Q.book.isin(REF)]
    long = pd.concat([Q.assign(side=1, q=Q.q1, fp=Q.loo), Q.assign(side=2, q=Q.q2, fp=1 - Q.loo)])
    long["ev"] = long.fp / long.q - 1
    long = long.join(last, on=["gid", "mkt", "line"]); long["cf"] = np.where(long.side == 1, long.closefair, 1 - long.closefair)
    long["slug"] = long.gid; polls = np.sort(long.t.unique())
    key = ["gid", "mkt", "line", "side"]
    best = long.sort_values("ev", ascending=False).drop_duplicates(key + ["t"])
    print(f"{M.gid.nunique()} games, {len(polls)} polls, {len(best):,} side-polls with a 6+ book price; share with a 2%+ price: {(best.ev>=.02).mean()*100:.1f}%")
    P1 = best[best.ev >= .02].sort_values("t").drop_duplicates(key)
    nx = {a: b for a, b in zip(polls, polls[1:])}; c = P1.assign(t2=P1.t.map(nx))
    P2 = c.merge(long[key + ["book", "t", "q"]].rename(columns={"t": "t2", "q": "q2b"}), on=key + ["book", "t2"])
    P2 = P2[(P2.t2 < P2.start) & (P2.q2b <= P2.q + 1e-9)].assign(q=lambda d: d.q2b, t=lambda d: d.t2)
    base = best.sort_values("t").drop_duplicates(key)

    def show(nm, P):
        P = P.dropna(subset=["cf"]).copy(); P = P[P.start - P.t > 5400]      # bought before the closing poll
        P["y"] = P.cf / P.q - 1
        for h, m in (("Sep 20-Nov 3", P.t < SPLIT), ("Nov 4 on", P.t >= SPLIT)):
            x = P[m]
            if len(x) < 20:
                print(f"{nm:34}{h:14}{len(x):5}  too few"); continue
            b = L.boot(x) * 100
            print(f"{nm:34}{h:14}{len(x):5} plays {x.gid.nunique():4} games  value vs close {x.y.mean()*100:+.2f}% [{np.percentile(b,5):+.2f}, {np.percentile(b,95):+.2f}]  median {x.y.median()*100:+.2f}%  beat close {(x.y>0).mean()*100:.0f}%")
    show("every side, best book", base); show("P1 2%+ over fair", P1); show("P2 still there next poll", P2)
    for s in ("nfl", "cfb", "mlb"):
        show(f"  P2 {s}", P2[P2.sport == s])
    for m in ("h2h", "spreads", "totals"):
        show(f"  P2 {m}", P2[P2.mkt == m])
    print("P2 by book:", P2.book.value_counts().to_dict())
    show("  P2 sportsbooks only", P2[P2.book.isin(["DK", "FD", "FAN", "MGM", "CZR", "BR"])])
    show("  P2 exchanges only", P2[~P2.book.isin(["DK", "FD", "FAN", "MGM", "CZR", "BR"])])
    pd.to_pickle((P1, P2, M), f"{OUT}/price_rules.pkl")


if __name__ == "__main__":
    main()
