#!/usr/bin/env python3
"""Q3: how much do well-rated bettors bet in play? Rating = all-time CLV score (equal weights,
k = 30) over ALL their pregame bets to 2026-10-31, 30+ bets. Compares the top decile with the rest."""
import numpy as np, pandas as pd
import lab

B = lab.load()
L = pd.read_pickle(f"{lab.OUT}/live.pkl")
g = B.groupby("wallet").clv.agg(["size", "mean"])
g = g[g["size"] >= 30]
g["score"] = g["mean"] * g["size"] / (g["size"] + 30)
g["tier"] = np.where(g.score >= g.score.quantile(0.9), "top10", "rest")
pre = B.groupby("wallet").usd.agg(pre_n="size", pre_usd="sum")
lv = L.groupby("wallet").usd.agg(live_n="size", live_usd="sum")
lv_games = L.groupby("wallet").slug.nunique().rename("live_games")
d = g.join(pre).join(lv).join(lv_games).fillna(0)
d["live_share_usd"] = d.live_usd / (d.live_usd + d.pre_usd)
d["any_live"] = d.live_n > 0
d["mostly_live"] = d.live_share_usd > 0.5
print(d.groupby("tier").agg(wallets=("score", "size"), any_live=("any_live", "mean"), mostly_live=("mostly_live", "mean"),
      median_live_share=("live_share_usd", "median"), mean_live_share=("live_share_usd", "mean"),
      median_live_games=("live_games", "median")).round(3).to_string())
t = d[d.tier == "top10"]
print("\ntop10 wallets with 10+ in-play games:", int((t.live_games >= 10).sum()), "of", len(t))
by = L[L.wallet.isin(t.index)].groupby("league").usd.agg(["size", "sum"])
print("top10 in-play fills by league\n", by.sort_values("size").to_string())
d.to_pickle(f"{lab.OUT}/wallet_tiers.pkl")
