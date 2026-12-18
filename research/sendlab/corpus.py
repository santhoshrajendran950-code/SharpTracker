#!/usr/bin/env python3
"""Send lab: the T-60 research corpus as one compact pickle (PRIVATE), files read in
parallel. Adds prior_vol / n_settled / n_won / days_active from each window's prior.json
(90 days BEFORE the window). `drift`, `month_pnl` and `clv*` are look-ahead and dropped."""
import glob, json, os, time
from multiprocessing import Pool
import pandas as pd

ROOT, OUT = os.path.expanduser("~/nl-research/windows"), os.path.expanduser("~/nl-research/sendlab")
KEEP = ("wallet slug league market side asset kickoff_ts t_ts stake entry now close won prior_hold prior_pnl "
        "two_sided decided typical n_open conv").split()


def one(f):
    d = os.path.dirname(f)
    pr = json.load(open(os.path.join(d, "prior.json"))) if os.path.exists(os.path.join(d, "prior.json")) else {}
    out = []
    for l in open(f):
        try:
            r = json.loads(l)
        except ValueError:
            continue
        x = {k: r.get(k) for k in KEEP}
        p = pr.get(r["wallet"], {})
        x.update(prior_vol=p.get("vol"), n_settled=p.get("n_settled"), n_won=p.get("n_won"),
                 days_active=p.get("days_active"), window=os.path.relpath(d, ROOT))
        out.append(x)
    return pd.DataFrame(out)


if __name__ == "__main__":
    t = time.time()
    fs = sorted(glob.glob(f"{ROOT}/*/*/bt_scored.jsonl") + glob.glob(f"{ROOT}/20*/bt_scored.jsonl"))
    fs = [f for f in fs if os.path.getsize(f) and "/_" not in f]
    with Pool(4) as p:
        D = pd.concat(p.map(one, fs, chunksize=1), ignore_index=True)
    n = len(D)
    D = D.drop_duplicates(["wallet", "slug", "asset", "t_ts"]).reset_index(drop=True)
    D.to_pickle(f"{OUT}/corpus.pkl")
    print(f"{len(fs)} files, {n:,} rows, {len(D):,} unique, {D.wallet.nunique():,} wallets, {D.slug.nunique():,} games, {time.time()-t:.0f}s")
    print(D.isna().mean().round(3).to_dict())
