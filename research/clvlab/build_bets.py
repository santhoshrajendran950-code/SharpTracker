#!/usr/bin/env python3
"""CLV lab step 2: one row per pregame BET = (wallet, outcome token) with its closing
line value, plus a table of in-play fills. Reads tape.pkl, the research slates and the
send-lab corpus closes. Output (PRIVATE): ~/nl-research/clvlab/{bets,live,tokens}.pkl

A fill is a bet on one outcome: BUY token at p, or SELL token at p == buy the other
outcome at 1-p, stake = shares * price paid. Close = last Polymarket price at or before
kickoff (corpus 1-minute history, else 1 - the other outcome's close, else the last
$2,500+ fill in the 10 minutes before kickoff, flagged). CLV = close / price - 1, the
expected return of the bet if the close is fair."""
import glob, json, os, re
import numpy as np, pandas as pd

ROOT = os.path.expanduser("~/nl-research/windows")
OUT = os.path.expanduser("~/nl-research/clvlab")


def mtype(q, league):
    q = q or ""
    if q.startswith("Spread") or "Handicap" in q or q.startswith("Split"):
        return "spread"
    if "O/U" in q or "Over/Under" in q or "Total" in q:
        return "total"
    if "end in a draw" in q:
        return "draw"
    if q.startswith("Will ") and " win on " in q:
        return "win3way"
    if re.search(r"\b(Map|Game|Set) \d", q):
        return "map"
    return "moneyline"


def jl(v):
    return v if isinstance(v, list) else json.loads(v or "[]")


def tokens():
    rows = []
    for f in glob.glob(f"{ROOT}/**/slate.json", recursive=True):
        if "/_" in f:
            continue
        for g in json.load(open(f))["games"]:
            for m in g["markets"]:
                t, o = jl(m.get("clobTokenIds")), jl(m.get("outcomes"))
                if len(t) != 2:
                    continue
                pr = [float(x) for x in jl(m.get("outcomePrices"))] if m.get("closed") else [None, None]
                for i in (0, 1):
                    won = pr[i] if pr[i] in (0.0, 1.0) else np.nan
                    rows.append(dict(token=str(t[i]), other=str(t[1 - i]), cid=m["conditionId"], slug=g["slug"],
                                     league=g["league"], q=m["question"], outcome=o[i] if i < len(o) else None,
                                     mtype=mtype(m["question"], g["league"]), won=won))
    return pd.DataFrame(rows).drop_duplicates("token").set_index("token")


if __name__ == "__main__":
    TK = tokens()
    C = pd.read_pickle(os.path.expanduser("~/nl-research/sendlab/corpus.pkl")).dropna(subset=["close"])
    C["asset"] = C.asset.astype(str)
    cc = C.groupby("asset").close.first()
    TK["close"] = cc.reindex(TK.index).values
    TK["close_src"] = np.where(TK.close.notna(), "hist", None)
    oc = 1 - cc.reindex(TK.other).values
    m = TK.close.isna() & ~np.isnan(oc)
    TK.loc[m, "close"], TK.loc[m, "close_src"] = oc[m.values], "hist_other"

    T = pd.read_pickle(f"{OUT}/tape.pkl")
    T = T[T.asset.isin(TK.index)].copy()
    buy = T.side.eq("BUY")
    T["token"] = np.where(buy, T.asset, TK.other.reindex(T.asset).values)
    T["px"] = np.where(buy, T.price, 1 - T.price)
    T["usd"] = T["size"] * T.px
    # tape fallback close: last fill in the 10 minutes before kickoff, in the bet-token frame
    pre = T[(T.timestamp < T.kick) & (T.timestamp >= T.kick - 600)].sort_values("timestamp")
    tc = pre.assign(p=np.where(pre.side.eq("BUY"), pre.price, 1 - pre.price)).groupby("asset").p.last()
    tc = pd.concat([tc, 1 - tc.rename(index=TK.other.reindex(tc.index))])
    tc = tc[~tc.index.duplicated()]
    m = TK.close.isna() & TK.index.isin(tc.index)
    TK.loc[m, "close"] = tc.reindex(TK.index[m]).values
    TK.loc[m, "close_src"] = "tape"
    TK.to_pickle(f"{OUT}/tokens.pkl")

    live = T[T.timestamp >= T.kick]
    live[["wallet", "token", "cid", "slug", "league", "timestamp", "kick", "px", "usd"]].to_pickle(f"{OUT}/live.pkl")

    P = T[T.timestamp < T.kick].sort_values("timestamp")
    P["pxu"] = P.px * P.usd
    g = P.groupby(["wallet", "token"])
    B = g.agg(cid=("cid", "first"), slug=("slug", "first"), kick=("kick", "first"), t0=("timestamp", "first"),
              t1=("timestamp", "last"), p0=("px", "first"), usd=("usd", "sum"), pxu=("pxu", "sum"),
              n_fills=("usd", "size")).reset_index()
    B["price"] = B.pxu / B.usd
    B = B.drop(columns="pxu")
    B = B.join(TK[["league", "q", "mtype", "won", "close", "close_src"]], on="token")
    # two-sided: same wallet bet both outcomes of one market pregame
    side_usd = B.groupby(["wallet", "cid"]).usd.agg(["sum", "max", "size"])
    B = B.join(side_usd.rename(columns={"sum": "cid_usd", "max": "cid_max", "size": "cid_sides"}), on=["wallet", "cid"])
    B["two_sided"] = (B.cid_sides > 1) & ((B.cid_usd - B.cid_max) >= 0.25 * B.cid_max)
    B["clv"] = B.close / B.price - 1
    B["clv_pts"] = B.close - B.price
    B["mins_pre"] = (B.kick - B.t0) / 60
    B.to_pickle(f"{OUT}/bets.pkl")
    ok = B.close.between(0.02, 0.98) & B.price.between(0.05, 0.95)
    print(len(B), "pregame bets;", B.wallet.nunique(), "wallets;", f"close known {B.close.notna().mean():.1%}",
          B.close_src.value_counts(dropna=False).to_dict())
    print("two-sided share", round(B.two_sided.mean(), 3), "| usable", ok.mean().round(3))
    print("mean CLV (usable, one-sided):", B[ok & ~B.two_sided].clv.mean().round(4), "| live fills", len(live))
    print(B[ok & ~B.two_sided].groupby("league").agg(n=("clv", "size"), clv=("clv", "mean"),
          wallets=("wallet", "nunique")).sort_values("n").to_string())
