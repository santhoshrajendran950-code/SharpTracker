#!/usr/bin/env python3
"""Speed test, Nov 1 to Dec 22 2026: follow the all-time top tenth by CLV (frozen 2026-10-31)
at the 5-minute price bar 5, 15, 30 and 60 minutes after their first fill on an outcome.
Close = last 5-minute bar that ends by kickoff (v2 appends a settlement point at the window end;
only bars ending at or before kickoff are used, and prices of 0 or 1 are dropped).
One play per outcome token (first top bettor). Fee: 0.75% peak taker rate, scaled by 4p(1-p)."""
import json, os
import numpy as np, pandas as pd

D = os.path.expanduser("~/nl-research/clvlab/nd")
act, ev, px = (json.load(open(f"{D}/{n}.json")) for n in ("activity", "events", "prices"))
from fetch_nd import ts


def fee(p):
    return 0.0075 * 4 * p * (1 - p)


# fee as a share of stake, expected at the close probability c
VENUE_FEE = {"polymarket": lambda p, c: 0.0075 * 4 * p * (1 - p),
             "novig": lambda p, c: 0.03 * (1 - p),
             "prophetx": lambda p, c: 0.02 * c * (1 - p) / p}


rows = []
for w, rr in act.items():
    for r in rr:
        e = ev.get(r.get("event_slug"))
        m = (e or {}).get("markets", {}).get(r.get("condition_id"))
        if not m or len(m["t"]) != 2 or str(r["token_id"]) not in m["t"]:
            continue
        k = ts(m["k"])
        if not k or r["timestamp"] >= k:
            continue
        i = m["t"].index(str(r["token_id"]))
        buy = r["side"] == "BUY"
        j = i if buy else 1 - i
        p = float(r["price"]) if buy else 1 - float(r["price"])
        won = None
        if m["closed"] and m["p"] and len(m["p"]) == 2 and float(m["p"][j]) in (0.0, 1.0):
            won = float(m["p"][j])
        rows.append(dict(wallet=w, token=m["t"][j], slug=r["event_slug"], q=m["q"], kick=k, t=r["timestamp"],
                         p=p, usd=float(r["size"]) * p, won=won, league=r["event_slug"].split("-")[0]))
F = pd.DataFrame(rows).sort_values("t")
B = F.groupby(["wallet", "token"]).agg(slug=("slug", "first"), league=("league", "first"), kick=("kick", "first"),
                                       t0=("t", "first"), p0=("p", "first"), usd=("usd", "sum"), won=("won", "first")).reset_index()
B = B[B.p0.between(0.05, 0.95) & (B.usd >= 500)]
P = B.sort_values("t0").drop_duplicates("token").copy()
print(len(F), "pregame fills;", len(B), "bets of $500+;", len(P), "plays (one per outcome);", P.wallet.nunique(), "bettors")

DEL = (5, 15, 30, 60)
out = {f"pf{d}": [] for d in DEL}
close, n_empty = [], 0
for tok, t0, k in zip(P.token, P.t0, P.kick):
    bars = [(int(a), float(b)) for a, b in (px.get(tok) or []) if 0 < float(b) < 1]
    pre = [b for a, b in bars if a + 300 <= k]
    n_empty += not bars
    close.append(pre[-1] if pre else np.nan)
    for d in DEL:
        nb = next((b for a, b in bars if a >= t0 + d * 60 and a + 300 <= k), np.nan)
        out[f"pf{d}"].append(nb)
P["close"] = close
for c, v in out.items():
    P[c] = v
P = P[P.close.notna()]
P["trader_clv"] = P.close / P.p0 - 1
print("no bars:", n_empty, "| plays with a close:", len(P))


def ci(x, g, reps=1000):
    d = pd.DataFrame({"x": x, "g": g}).groupby("g").x.agg(["sum", "size"]).values
    rng = np.random.default_rng(2)
    bs = [(lambda s: s[0] / s[1])(d[rng.integers(0, len(d), len(d))].sum(0)) for _ in range(reps)]
    return x.mean(), *np.percentile(bs, [5, 95])


print(f"\ntrader's own CLV {P.trader_clv.mean():+.4f} on {len(P)} plays")
for d in DEL:
    x = P[P[f"pf{d}"].notna()]
    pf = x[f"pf{d}"]
    a = ci((x.close / pf - 1).values, x.slug.values)
    b = ci((x.close / pf - 1 - fee(pf)).values, x.slug.values)
    g = x[x.won.notna()]
    r = ci((g.won / g[f"pf{d}"] - 1 - fee(g[f"pf{d}"])).values, g.slug.values)
    print(f"+{d:2d} min: plays {len(x):5d}  trader {x.trader_clv.mean():+.4f}  follower {a[0]:+.4f} [{a[1]:+.4f},{a[2]:+.4f}]"
          f"  after fee {b[0]:+.4f} [{b[1]:+.4f},{b[2]:+.4f}]  ROI after fee {r[0]:+.4f} [{r[1]:+.4f},{r[2]:+.4f}] ({len(g)})")
print("\nfollower CLV after each venue's taker fee (same Polymarket price as a stand-in)")
for d in DEL:
    x = P[P[f"pf{d}"].notna()]
    pf = x[f"pf{d}"]
    parts = []
    for v, fn in VENUE_FEE.items():
        c = ci((x.close / pf - 1 - fn(pf, x.close)).values, x.slug.values)
        parts.append(f"{v} {c[0]:+.4f} [{c[1]:+.4f},{c[2]:+.4f}]")
    print(f"+{d:2d} min:", "  ".join(parts))
x = P[P.pf5.notna()]
x = x.assign(fc=x.close / x.pf5 - 1 - fee(x.pf5))
print("\n+5 min after fee, by league (30+ plays)")
L = x.groupby("league").fc.agg(["size", "mean"])
print(L[L["size"] >= 30].sort_values("size", ascending=False).round(4).to_string())
for w in ("0x6e82", "0x6a72"):
    y = x[x.wallet.str.startswith(w)]
    print(w, "plays", len(y), "trader clv", round(y.trader_clv.mean(), 4), "+5 after fee", round(y.fc.mean(), 4))
P.to_pickle(f"{D}/speed_plays.pkl")
