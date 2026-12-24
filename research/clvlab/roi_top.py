#!/usr/bin/env python3
"""Do the top-CLV bettors also show a long-run positive ROI on their own bets?
Pregame bets, Sep 2025 to Oct 2026, graded on results. Flat ROI = mean(won/price - 1);
z = sum(won - price) / sqrt(sum price(1-price)) (luck alone gives z >= 1.645 for 5% of bettors).
Same-game legs are counted separately, so z is a little generous."""
import numpy as np, pandas as pd
import lab

B = lab.load()
B = B[(B.kick < lab.HOLD_END) & B.won.notna()]
top = pd.read_pickle(f"{lab.OUT}/top_oct31.pkl")
B["r"] = B.won / B.price - 1
B["e"] = B.won - B.price
B["v"] = B.price * (1 - B.price)
B["pnl"] = B.usd * B.r
B["h1"] = B.kick < lab.DEV_END + 0


def summ(g):
    return pd.Series({"bets": len(g), "games": g.slug.nunique(), "days": (g.kick.max() - g.kick.min()) / 86400,
                      "clv": g.clv.mean(), "roi": g.r.mean(), "z": g.e.sum() / np.sqrt(g.v.sum()),
                      "usd_roi": g.pnl.sum() / g.usd.sum(), "pnl": g.pnl.sum(),
                      "roi_h1": g.r[g.h1].mean(), "n_h1": g.h1.sum(), "roi_h2": g.r[~g.h1].mean(), "n_h2": (~g.h1).sum(),
                      "top_league": g.league.value_counts().index[0]})


W = B.groupby("wallet").filter(lambda g: len(g) >= 10).groupby("wallet")[B.columns].apply(summ)
W["tier"] = np.where(W.index.isin(top.index), "top_clv", "rest")
pd.set_option("display.width", 250)
print(W.groupby("tier").agg(bettors=("z", "size"), median_bets=("bets", "median"), median_days=("days", "median"),
      share_roi_pos=("roi", lambda x: (x > 0).mean()), share_z165=("z", lambda x: (x >= 1.645).mean()),
      share_z2=("z", lambda x: (x >= 2).mean()), mean_roi=("roi", "mean")).round(3).to_string())
t = W[W.tier == "top_clv"]
print("\ntop-CLV bettors with z >= 1.645:", int((t.z >= 1.645).sum()), "of", len(t), "| expected by luck:", round(0.05 * len(t), 1))
print("of those with 100+ bets and 90+ days:", int(((t.z >= 1.645) & (t.bets >= 100) & (t.days >= 90)).sum()),
      "of", int(((t.bets >= 100) & (t.days >= 90)).sum()))
both = t[(t.n_h1 >= 20) & (t.n_h2 >= 20)]
print("positive in both halves (20+ bets each):", int(((both.roi_h1 > 0) & (both.roi_h2 > 0)).sum()), "of", len(both),
      "| rank corr of half-1 vs half-2 ROI:", round(both.roi_h1.rank().corr(both.roi_h2.rank()), 2))
show = t.sort_values("z", ascending=False).head(15)
show.index = [w[:6] + "…" + w[-4:] for w in show.index]
print(show[["top_league", "bets", "games", "days", "clv", "roi", "z", "usd_roi", "pnl", "roi_h1", "n_h1", "roi_h2", "n_h2"]].round(3).to_string())
W.to_pickle(f"{lab.OUT}/roi_by_wallet.pkl")
