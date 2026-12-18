#!/usr/bin/env python3
"""Send lab step 6, on the real emails: when to bet, at which price, and how much."""
import glob, os, re, sys
import numpy as np, pandas as pd
import lab as L
from lab import OUT
from live import HOLD0
from live_rules import line
import prices as PR
from prices_check import same
from sizing import table

S, G, N = pd.read_pickle(f"{OUT}/live_feat.pkl")


def at(P, q, vig=L.VIG):
    P = P.assign(now=q).dropna(subset=["now", "won"]); P["y"] = np.where(P.won == 1, 1 / np.minimum(.99, P.now + vig) - 1, -1.)
    return P.assign(fclv=(P.close - P.now) * 100)


def timing(S):
    print("== Timing, same emailed plays (those with every price)")
    X = S.dropna(subset=["now", "now30", "t60", "close", "won"]); X = X[X.t < X.kickoff_ts - 5400]
    for nm, q in (("right after the email", X.now), ("30 minutes later", X.now30), ("an hour before the game", X.t60), ("at the close", X.close)):
        line(nm, at(X, q))
    f = S.dropna(subset=["low", "won"]); fill = (f.low <= f.entry) | (f.now <= f.entry)
    line(f"resting bid at trader's price: filled {fill.mean()*100:.0f}%", at(f[fill], np.minimum(f.entry, f.now)[fill], 0)); line("  the unfilled ones, at send", f[~fill])


def book_prices(S):
    D, k = PR.quotes(); M = PR.two_way(D, k); M = M[~M.book.isin(PR.REF | {"OPENLY"})]
    M["day"] = pd.to_datetime(M.start, unit="s", utc=True).dt.tz_convert("America/New_York").dt.strftime("%Y-%m-%d")
    by = {k: g for k, g in M.groupby(["sport", "day"])}; out = []
    for r in S.itertuples():
        c = by.get((r.slug.split("-")[0], r.slug[-10:])); out.append(np.nan)
        if c is None or re.match(r"^\d[HQ]", r.market) or " vs. " not in r.game:
            continue
        a, b = r.game.split(" vs. ", 1)
        t = c[["home", "away"]].drop_duplicates()
        t = [(h, w, same(a, h)) for h, w in zip(t.home, t.away) if (same(a, h) and same(b, w)) or (same(a, w) and same(b, h))]
        if len(t) != 1:
            continue
        h, w, ahome = t[0]; c = c[(c.home == h) & (c.away == w) & (c.t >= r.t) & (c.t <= r.t + 5400)]
        g = re.match(r"^Spread: (.+) \((-?[\d.]+)\)$", r.market); o = re.search(r"O/U ([\d.]+)$", r.market)
        if g:
            home_line = float(g[2]) if same(g[1], h) else -float(g[2]); c = c[(c.mkt == "spreads") & (c.line == home_line)]; first = same(r.side, h)
        elif o:
            c = c[(c.mkt == "totals") & (c.line == float(o[1]))]; first = r.side == "Over"
        elif r.market == r.game:
            c = c[c.mkt == "h2h"]; first = same(r.side, h)
        else:
            continue
        if len(c):
            c = c[c.t == c.t.min()]; out[-1] = (c.q1 if first else c.q2).min()
    return np.array(out)


if __name__ == "__main__":
    timing(S)
    S["book"] = book_prices(S); B = S.dropna(subset=["book"])
    print(f"\n== P3: best of eight books after the email, NFL/NCAAF/MLB ({len(B)} plays matched)")
    for h, m in (("to Nov 3", B.t < HOLD0), ("Nov 4 on", B.t >= HOLD0), ("all", B.t > 0)):
        x = B[m]
        if len(x) < 10:
            continue
        line(f"Polymarket + 1.5, {h}", x); line(f"best book, {h}", at(x, x.book, 0))
        print(f"    book price minus Polymarket price: {((x.book-x.now)*100).mean():+.2f} pts; book below Polymarket {((x.book<=x.now).mean()*100):.0f}%")
    v = B[B.book <= B.now]; line("only if a book matches or beats Polymarket", at(v, v.book, 0)); v = B[B.book > B.now]; line("  the rest, at the book", at(v, v.book, 0))
    S["month"] = pd.to_datetime(S.t, unit="s").dt.strftime("%Y-%m")
    table(S[S.t >= HOLD0], "Sizing the real emails, Nov 4 on"); table(S, "Sizing the real emails, all")
    print("\n== Volume"); A = pd.read_json(f"{OUT}/sends.json"); d = pd.to_datetime(A.t, unit="s" if A.t.dtype != "datetime64[ns]" else None).dt.strftime("%Y-%m-%d")
    A["wk"] = pd.to_datetime(d).dt.to_period("W").astype(str); print(A.groupby("wk").agg(plays=("side", "size"), traders=("user", "nunique")).T.to_string())
    print("\n== Wider pool: any pool wallet, no quality gate, nobody in the pool opposite (T-60)")
    n = N[(N.kickoff_ts >= HOLD0) & (N.any_opp == 0)].drop_duplicates(["slug", "market", "side"]); line("every pool position, unopposed", n)
    line("every pool position", N[N.kickoff_ts >= HOLD0].drop_duplicates(["slug", "market", "side"]))
    print(); L_ = S[S.t >= HOLD0]; line("CUR emails graded at T-60 instead (seen before it)", at(L_[L_.t < L_.kickoff_ts - 3600], L_[L_.t < L_.kickoff_ts - 3600].t60))
