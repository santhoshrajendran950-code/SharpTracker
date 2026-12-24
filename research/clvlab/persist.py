#!/usr/bin/env python3
"""Q1 on DEV only: does a bettor's earlier CLV in a segment predict the CLV of their next bets
in that segment? Grid over weighting x granularity x shrinkage. Reports, per config,
rank correlation of rating vs bet CLV among rated bets (10+ prior bets in segment),
and top-decile-minus-rest CLV."""
import sys
import numpy as np, pandas as pd
def spearmanr(a, b):
    return (np.corrcoef(pd.Series(a).rank(), pd.Series(b).rank())[0, 1],)
import lab

B = lab.load()
per = sys.argv[1] if len(sys.argv) > 1 else "dev"
rows = []
for wn, wf in lab.WEIGHTS.items():
    w = wf(B.rel.values, B.usd.values)
    for ln, cols in lab.LEVELS.items():
        st = lab.pit(B, cols, w)
        for k in (10, 30, 100):
            s, neff, t, n = lab.score(st, k)
            m = (B.period.values == per) & (n >= 10)
            y, sc = B.clv.values[m], s[m]
            top = sc >= np.quantile(sc, 0.9)
            rows.append(dict(weight=wn, level=ln, k=k, n_rated=int(m.sum()), rho=spearmanr(sc, y)[0],
                             top=y[top].mean(), rest=y[~top].mean(), diff=y[top].mean() - y[~top].mean()))
R = pd.DataFrame(rows)
pd.set_option("display.width", 200)
print(R.sort_values("rho", ascending=False).round(4).to_string(index=False))
R.to_csv(f"{lab.OUT}/persist_{per}.csv", index=False)
