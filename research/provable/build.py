#!/usr/bin/env python3
"""Step 3: one row per bet = (wallet, outcome token) on a sports game market, from the
pulled position histories. Flags market makers. Output (PRIVATE): bets.pkl, wallets.pkl"""
import glob, json, os
import numpy as np, pandas as pd
import pv

if __name__ == "__main__":
    rows, meta = [], []
    for f in glob.glob(os.path.join(pv.OUT, "hist", "*.json")):
        d = json.load(open(f))
        cols = d["cols"]
        st = {k: d[k]["status"] for k in ("CLOSED", "OPEN")}
        meta.append(dict(wallet=d["wallet"], n_closed=d["CLOSED"]["n_all"], n_open=d["OPEN"]["n_all"],
                         closed_st=st["CLOSED"], open_st=st["OPEN"]))
        for k in ("CLOSED", "OPEN"):
            for r in d[k]["rows"]:
                rows.append([d["wallet"], k] + r)
    B = pd.DataFrame(rows, columns=["wallet", "arm"] + cols)
    M = pd.DataFrame(meta).set_index("wallet")
    n0 = len(B)
    B = B.sort_values("arm").drop_duplicates(["wallet", "token_id"])          # CLOSED wins a tie
    B = B.rename(columns={"condition_id": "cid", "token_id": "token", "event_slug": "event", "avg_price": "p"})
    for c in ("p", "total_size", "total_pnl", "realized_pnl", "entry_fees_usdc", "total_cost_usdc", "current_price"):
        B[c] = pd.to_numeric(B[c], errors="coerce").fillna(0.0)
    B["league"] = B.event.map(pv.game_league)
    B["gdate"] = pd.to_datetime(B.event.map(pv.game_date), errors="coerce")
    B["game"] = B.event.str.replace(r"(-20\d\d-\d\d-\d\d).*$", r"\1", regex=True)
    B["cost"] = B.total_size * B.p
    B["pnl"] = B.total_pnl
    B["r"] = B.pnl / B.cost.where(B.cost > 0)
    # conservative: assumes pnl does not yet deduct buy fees (total_cost_usdc is the CURRENT holding only)
    B["r_net"] = (B.pnl - B.entry_fees_usdc) / (B.cost + B.entry_fees_usdc).where(B.cost > 0)
    B["resolved"] = B.arm.eq("CLOSED") | (B.current_price <= 0.001) | (B.current_price >= 0.999)
    # market makers: both outcomes of one market held, in >20% of the wallet's game markets (all rows)
    sides = B.groupby(["wallet", "cid"]).token.nunique()
    mm = (sides > 1).groupby("wallet").mean()
    M["two_side_share"] = mm.reindex(M.index).fillna(0)
    M["mm"] = M.two_side_share > 0.20
    M["game_markets"] = B.groupby("wallet").cid.nunique().reindex(M.index).fillna(0)
    B["keep"] = (B.resolved & (B.cost >= 10) & B.p.between(0.02, 0.98) & B.r.notna() & B.gdate.notna()
                 & (B.gdate < "2026-12-21"))
    B["mm"] = B.wallet.map(M.mm)
    B.to_pickle(os.path.join(pv.OUT, "bets.pkl"))
    M.to_pickle(os.path.join(pv.OUT, "wallets.pkl"))
    print(f"{n0} rows -> {len(B)} positions on game markets; {B.wallet.nunique()} wallets with any")
    print("pull status:", M.closed_st.value_counts().to_dict(), M.open_st.value_counts().to_dict())
    print("market makers:", int(M.mm.sum()), "of", len(M))
    k = B[B.keep & ~B.mm]
    print("kept bets", len(k), "wallets", k.wallet.nunique(), "| by year", k.gdate.dt.year.value_counts().sort_index().to_dict())
    print("drop reasons: unresolved", (~B.resolved).sum(), "cost<10", (B.cost < 10).sum(),
          "p out of range", (~B.p.between(0.02, 0.98)).sum())
