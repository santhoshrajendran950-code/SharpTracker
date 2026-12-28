#!/usr/bin/env python3
"""Track record of wallets from their pulled position histories (~/nl-research/getsonbase/hist):
2026 resolved sports bets of any size ($1+), market-maker share, soccer share, pregame share,
entry lead vs kickoff, flat ROI and a game-clustered z (outcome vs price), overall and for
soccer pregame bets. Kickoffs from gamma (cached). Writes eval.pkl (PRIVATE)."""
import glob, json, os, sys
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode
import numpy as np, pandas as pd
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "provable"))
import pv
from style_pool import SOCCER, TOP

D = os.path.expanduser("~/nl-research/getsonbase")
KP = os.path.join(D, "kick_all.json")


def load(f):
    d = json.load(open(f)); c = d["cols"]
    R = pd.DataFrame([r for k in ("CLOSED", "OPEN") for r in d[k]["rows"]], columns=c)
    R["arm"] = ["C"] * len(d["CLOSED"]["rows"]) + ["O"] * len(d["OPEN"]["rows"])
    R["wallet"] = d["wallet"]
    return R


def kicks(events):
    k = json.load(open(KP)) if os.path.exists(KP) else {}
    for l in [os.path.join(pv.OUT, "kickoffs.json"), os.path.join(D, "kick.json")]:
        for e, v in json.load(open(l)).items():
            k.setdefault(e, v)
    todo = [e for e in events if e not in k]
    def look(ch):
        d = pv.get("https://gamma-api.polymarket.com/events?" + urlencode([("slug", s) for s in ch]))
        return {e["slug"]: e.get("startTime") or e.get("endDate") for e in (d or [])}
    with ThreadPoolExecutor(4) as ex:
        for got in ex.map(look, [todo[i:i + 20] for i in range(0, len(todo), 20)]):
            k.update(got)
    json.dump(k, open(KP, "w"))
    return k


def z(X):
    g = X.assign(R=X.won - X.p, V=X.p * (1 - X.p)).groupby("game")[["R", "V"]].sum()
    return g.R.sum() / np.sqrt(g.V.sum()) if len(g) else np.nan


if __name__ == "__main__":
    files = sys.argv[1:] or glob.glob(os.path.join(D, "hist", "*.json"))
    B = pd.concat([load(f) for f in files], ignore_index=True)
    B = B.sort_values("arm").drop_duplicates(["wallet", "token_id"])
    for c in ("avg_price", "total_size", "total_pnl", "current_price", "first_entry_at"):
        B[c] = pd.to_numeric(B[c], errors="coerce")
    B["p"] = B.avg_price; B["cost"] = B.total_size * B.p
    B["league"] = B.event_slug.map(pv.game_league)
    B["gdate"] = pd.to_datetime(B.event_slug.map(pv.game_date), errors="coerce")
    B["game"] = B.event_slug.str.replace(r"(-20\d\d-\d\d-\d\d).*$", r"\1", regex=True)
    sides = B.groupby(["wallet", "condition_id"]).token_id.nunique()
    mm = (sides > 1).groupby("wallet").mean()
    B["resolved"] = B.arm.eq("C") | (B.current_price <= 0.001) | (B.current_price >= 0.999)
    B = B[B.resolved & (B.cost >= 1) & B.p.between(0.02, 0.98) & (B.gdate >= "2026-01-01") & (B.gdate < "2026-12-21")].copy()
    B["soccer"] = B.league.isin(SOCCER); B["top"] = B.league.isin(TOP)
    k = kicks(sorted(B[B.soccer].event_slug.unique()))
    kt = pd.to_datetime(B.event_slug.map(k), utc=True, errors="coerce")
    B["lead"] = ((kt - pd.Timestamp(0, tz="UTC")) / pd.Timedelta(seconds=1) - B.first_entry_at) / 60
    B["pre"] = B.lead > 0
    B["r"] = B.total_pnl / B.cost
    B["won"] = B.total_pnl > 0
    B["kind"] = np.where(B.title.str.startswith("Spread"), "spread", np.where(B.title.str.contains("O/U"), "total", "ml"))
    B.to_pickle(os.path.join(D, "eval_bets.pkl"))
    out = []
    for w, X in B.groupby("wallet"):
        S = X[X.soccer & X.pre]
        out.append(dict(wallet=w, bets=len(X), two_side=mm.get(w, 0), soccer=X.soccer.mean(), top=S.top.mean() if len(S) else np.nan,
                        pre_soc=X[X.soccer].pre.mean(), lead_med=S.lead.median(), mid=S.p.between(.3, .7).mean(),
                        non_ml=(S.kind != "ml").mean(), stake_med=X.cost.median(), roi=X.r.mean(), z=z(X),
                        sp_bets=len(S), sp_roi=S.r.mean(), sp_z=z(S), first=X.gdate.min().date(), last=X.gdate.max().date()))
    E = pd.DataFrame(out).set_index("wallet")
    p = os.path.join(D, "eval.pkl")
    if os.path.exists(p):
        E = pd.concat([pd.read_pickle(p).drop(E.index, errors="ignore"), E])
    E.to_pickle(p)
    print(E.round(2).to_string())
