#!/usr/bin/env python3
"""Clean pregame record from actual fills: newest MAX_FILLS trade fills (newest PER_WALLET pregame bets priced) of each wallet
(/v2/activity type TRADE, cursor resent with all filters), soccer and other game markets,
BUY fills before kickoff only. Per (wallet, token): pregame VWAP, close = price at kickoff,
won = token resolved to 1 (from prices-history after the game). Flat ROI = won/vwap - 1.
Writes ~/nl-research/getsonbase/fills_clv.pkl (PRIVATE)."""
import json, os, sys
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "provable"))
import pv, clvlib
from evaluate import kicks
from style_pool import SOCCER

D = os.path.expanduser("~/nl-research/getsonbase")
MAX_FILLS = 15000
PER_WALLET = 400


def fills(w):
    q = {"user": w, "type": "TRADE", "limit": 500}; rows, cur = [], None
    while len(rows) < MAX_FILLS:
        d = pv.get("https://data-api.polymarket.com/v2/activity?" + urlencode(dict(q, cursor=cur) if cur else q))
        if not d:
            break
        rows += [{k: r.get(k) for k in ("timestamp", "side", "token_id", "size", "price", "event_slug", "title")} for r in d["data"]]
        cur = (d.get("pagination") or {}).get("next_cursor")
        if not cur or not d["data"]:
            break
    return w, rows


if __name__ == "__main__":
    W = json.load(open(sys.argv[1]))
    with ThreadPoolExecutor(4) as ex:
        got = list(ex.map(fills, W))
    F = pd.DataFrame([dict(r, wallet=w) for w, rows in got for r in rows])
    F = F[F.event_slug.map(pv.game_league).notna()].copy()
    F["league"] = F.event_slug.map(pv.game_league)
    k = kicks(sorted(F.event_slug.unique()))
    F["kick"] = pd.to_datetime(F.event_slug.map(k), utc=True, errors="coerce").map(lambda t: t.timestamp() if pd.notna(t) else np.nan)
    F = F[F.kick.notna() & (F.kick < pd.Timestamp("2026-12-21", tz="UTC").timestamp())]
    F["live"] = F.timestamp >= F.kick
    share = F.groupby("wallet").apply(lambda g: pd.Series(dict(fills=len(g), live_fill_share=(g.live * g["size"] * g.price).sum() / (g["size"] * g.price).sum(),
                                                                sell_share=(g.side == "SELL").mean())))
    P = F[(F.side == "BUY") & ~F.live].assign(usd=lambda x: x["size"] * x.price)
    P = P.groupby(["wallet", "token_id"]).agg(usd=("usd", "sum"), sz=("size", "sum"), kick=("kick", "first"), event=("event_slug", "first"),
                                             league=("league", "first"), title=("title", "first"), first=("timestamp", "min")).reset_index()
    P["vwap"] = P.usd / P.sz
    P = P[P.vwap.between(0.02, 0.98)]
    P = P.sort_values("kick").groupby("wallet").tail(PER_WALLET)      # newest pregame bets only, to bound the pricing calls
    with ThreadPoolExecutor(6) as ex:
        P["close"] = list(ex.map(lambda a: clvlib.price_at(*a), zip(P.token_id, P.kick)))
        P["final"] = list(ex.map(lambda a: clvlib.price_at(a[0], a[1] + 3 * 86400), zip(P.token_id, P.kick)))
    P["close"] = pd.to_numeric(P.close, errors="coerce"); P["final"] = pd.to_numeric(P.final, errors="coerce")
    P = P[P.final.notna() & ((P.final <= 0.02) | (P.final >= 0.98))]
    P["won"] = (P.final >= 0.98).astype(float)
    P["clv"] = (P.close / P.vwap - 1).where(P.close.between(0.03, 0.97))
    P["r"] = P.won / P.vwap - 1
    P["soccer"] = P.league.isin(SOCCER)
    tag = sys.argv[2] if len(sys.argv) > 2 else ""
    P.to_pickle(os.path.join(D, f"fills_clv{tag}.pkl")); share.to_pickle(os.path.join(D, f"fills_share{tag}.pkl"))
    def z(g):
        gg = g.assign(game=g.event.str.replace(r"(-20\d\d-\d\d-\d\d).*$", r"\1", regex=True), R=g.won - g.vwap, V=g.vwap * (1 - g.vwap)).groupby("game")[["R", "V"]].sum()
        return gg.R.sum() / np.sqrt(gg.V.sum())
    out = P.groupby("wallet").apply(lambda g: pd.Series(dict(bets=len(g), soccer=g.soccer.mean(), first=pd.Timestamp(g["first"].min(), unit="s").date(),
        stake=g.usd.median(), roi=g.r.mean(), z=z(g), clv=g.clv.mean(), clv_med=g.clv.median(), beat=(g.clv > 0).mean(), clv_n=g.clv.notna().sum())))
    print(out.join(share).round(3).to_string())
