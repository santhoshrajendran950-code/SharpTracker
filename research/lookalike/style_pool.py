#!/usr/bin/env python3
"""Score the EXP-044 8,000-wallet pool for getsonbase's style, ignoring stake size.
Style = soccer, pregame, first entry in the last ~2h before kickoff (lineup window),
mid prices (0.30-0.70), several markets per game (moneyline + spread + total).
Reads ~/nl-research/provable/bets.pkl + kickoffs.json. Writes style_pool.pkl (PRIVATE)."""
import json, os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "provable"))
import pv

SOCCER = {x["sport"] for x in json.load(open(os.path.join(pv.OUT, "raw", "sports.json"))) if "100350" in x["tags"].split(",")}
TOP = {"epl", "lal", "bun", "sea", "fl1", "ucl"}

if __name__ == "__main__":
    B = pd.read_pickle(os.path.join(pv.OUT, "bets.pkl"))
    B = B[B.keep & ~B.mm & (B.gdate >= "2026-01-01")].copy()       # 2026 only: current style
    kick = json.load(open(os.path.join(pv.OUT, "kickoffs.json")))
    k = pd.to_datetime(B.event.map(kick), utc=True, errors="coerce")
    B["kick"] = (k - pd.Timestamp(0, tz="UTC")) / pd.Timedelta(seconds=1)
    B["lead"] = (B.kick - B.first_entry_at) / 60
    B["soccer"] = B.league.isin(SOCCER)
    B["top"] = B.league.isin(TOP)
    B["pre"] = B.lead > 0
    B["lineup"] = B.lead.between(15, 120)
    B["mid"] = B.p.between(0.30, 0.70)
    B["kind"] = np.where(B.title.str.startswith("Spread"), "spread", np.where(B.title.str.contains("O/U"), "total", "ml"))
    B["won"] = B.pnl > 0
    B.to_pickle(os.path.join(pv.OUT, "bets2026_style.pkl"))
    g = B.groupby("wallet")
    S = g.agg(bets=("r", "size"), games=("game", "nunique"), soccer=("soccer", "mean"), pre=("pre", "mean"),
              lineup=("lineup", "mean"), mid=("mid", "mean"), top=("top", "mean"),
              med_stake=("cost", "median"), roi=("r", "mean"), roi_net=("r_net", "mean"))
    S["mk_per_game"] = S.bets / S.games
    S["non_ml"] = g.kind.apply(lambda s: (s != "ml").mean())
    # z: outcomes vs price, by game (correlated legs summed), as in EXP-044
    B["sd"] = np.sqrt((1 - B.p) / B.p)
    gg = B.groupby(["wallet", "game"]).agg(R=("r", "sum"), V=("sd", lambda s: s.sum() ** 2))
    w = gg.groupby("wallet").agg(R=("R", "sum"), V=("V", "sum"))
    S["z"] = w.R / np.sqrt(w.V)
    # soccer-pregame-only performance
    Q = B[B.soccer & B.pre]
    S["sp_bets"] = Q.groupby("wallet").r.size().reindex(S.index).fillna(0)
    S["sp_roi"] = Q.groupby("wallet").r.mean().reindex(S.index)
    gq = Q.groupby(["wallet", "game"]).agg(R=("r", "sum"), V=("sd", lambda s: s.sum() ** 2)).groupby("wallet").sum()
    S["sp_z"] = (gq.R / np.sqrt(gq.V)).reindex(S.index)
    # style score 0..1: mean of the five traits getsonbase shows near 1
    S["style"] = (S.soccer + S.pre + S.lineup + S.mid + np.clip(S.non_ml / 0.47, 0, 1)) / 5
    S.to_pickle(os.path.join(pv.OUT, "style_pool.pkl"))
    print(len(S), "wallets with 2026 bets")
    print(S.describe().round(2).T[["mean", "50%", "max"]])
