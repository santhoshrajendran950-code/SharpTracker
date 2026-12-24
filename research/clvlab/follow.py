#!/usr/bin/env python3
"""Q2: follow the plays of well-rated bettors at a price a follower could really get.
Play = first fill of a bet by a wallet whose point-in-time rating passes the rule.
One play per outcome token (the first qualifying bettor). Follower price = the next $2,500+
buy of that outcome by another wallet, 60 s or more after the trigger and before kickoff.
Graded: CLV at follower price (close / pf - 1), the same after a 1.5 pt cost, and result ROI.
    python3 follow.py dev val          # periods to print
"""
import sys
import numpy as np, pandas as pd
import lab

PERIODS = sys.argv[1:] or ["dev"]
COST = 0.015
B = lab.load()
w = np.ones(len(B))
K = 30
S = {ln: lab.score(lab.pit(B, cols, w), K) for ln, cols in (("all", []), ("league", ["league"]))}
SM = {ln: lab.score(lab.pit(B, cols, w, window=lab.MONTH), K) for ln, cols in (("all", []), ("league", ["league"]))}

# thresholds fixed on dev rated bets
dev = (B.period.values == "dev")
TH = {ln: np.quantile(S[ln][0][dev & (S[ln][3] >= 10)], [0.9, 0.97]) for ln in S}

# follower price lookup: buys of each token in the bet-token frame
T = pd.read_pickle(f"{lab.OUT}/tape.pkl")
TK = pd.read_pickle(f"{lab.OUT}/tokens.pkl")
T = T[T.asset.isin(TK.index) & (T.timestamp < T.kick)]
buy = T.side.eq("BUY")
F = pd.DataFrame({"token": np.where(buy, T.asset, TK.other.reindex(T.asset).values),
                  "px": np.where(buy, T.price, 1 - T.price), "ts": T.timestamp.values, "wallet": T.wallet.values})
F = F.sort_values(["token", "ts"]).reset_index(drop=True)
tok_codes, tok_idx = np.unique(F.token.values, return_inverse=True)
fk = tok_idx * lab.BIG + (F.ts.values - lab.T0)


def follower(plays):
    ti = np.searchsorted(tok_codes, plays.token.values)
    ti = np.where((ti < len(tok_codes)) & (tok_codes[np.minimum(ti, len(tok_codes) - 1)] == plays.token.values), ti, -1)
    start = np.searchsorted(fk, ti * lab.BIG + (plays.t0.values + 60 - lab.T0), side="left")
    pf, lag = np.full(len(plays), np.nan), np.full(len(plays), np.nan)
    for j, (s, t, wl, k) in enumerate(zip(start, ti, plays.wallet.values, plays.kick.values)):
        if t < 0:
            continue
        i = s
        while i < len(F) and tok_idx[i] == t and F.ts.values[i] < k:
            if F.wallet.values[i] != wl:
                pf[j], lag[j] = F.px.values[i], F.ts.values[i] - plays.t0.values[j]
                break
            i += 1
    return pf, lag


def rule_mask(name):
    lv, q, hot = name.split(":")
    s, neff, t, n = S[lv]
    sm, _, _, nm = SM[lv]
    m = (n >= 10) & (s >= TH[lv][0 if q == "q90" else 1])
    if hot == "hot":
        m &= (nm >= 5) & (sm > 0)
    elif hot == "notcold":
        m &= ~((nm >= 5) & (sm <= 0))
    return m


RULES = sys.argv[-1].split(",") if ":" in sys.argv[-1] else [f"{lv}:{q}:{h}" for lv in ("all", "league") for q in ("q90", "q97") for h in ("any", "notcold", "hot")]
PERIODS = [p for p in PERIODS if ":" not in p]
out = []
for r in RULES:
    m = rule_mask(r) & np.isin(B.period.values, PERIODS)
    P = B[m].sort_values("t0").drop_duplicates("token").copy()
    # trader's first-fill price is p0; follower price from the tape
    P["pf"], P["lag"] = follower(P)
    for close_rule in ("any", "within2c"):
        Q = P[P.pf.notna()]
        if close_rule == "within2c":
            Q = Q[Q.pf <= Q.p0 + 0.02]
        Q = Q[Q.pf.between(0.03, 0.97)]
        for per in PERIODS:
            x = Q[Q.period == per]
            g = x[x.won.notna()]
            out.append(dict(rule=r, price=close_rule, period=per, plays=len(P[P.period == per]), filled=len(x),
                            lag_min=x.lag.median() / 60, trader_clv=x.clv.mean(), f_clv=(x.close / x.pf - 1).mean(),
                            f_clv_cost=(x.close / (x.pf + COST) - 1).mean(),
                            f_pts=(x.close - x.pf).mean() * 100, fast_n=(x.lag <= 600).sum(),
                            fast_f_clv=(x.close / x.pf - 1)[x.lag <= 600].mean(),
                            roi_cost=(g.won / (g.pf + COST) - 1).mean(), graded=len(g)))
    # resting order at the trader's own first price: filled if another wallet buys at or below it later
    for per in PERIODS:
        x = P[(P.period == per)]
        out.append(dict(rule=r, price="limit_at_p0", period=per, plays=len(x),
                        filled=int((x.pf <= x.p0).sum()), f_clv=(x.close / x.p0 - 1)[x.pf <= x.p0].mean(),
                        f_pts=(x.close - x.p0)[x.pf <= x.p0].mean() * 100))
R = pd.DataFrame(out)
pd.set_option("display.width", 250)
print("thresholds", {k: v.round(4).tolist() for k, v in TH.items()})
print(R.round(4).to_string(index=False))
R.to_csv(f"{lab.OUT}/follow_{'_'.join(PERIODS)}.csv", index=False)
