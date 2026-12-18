#!/usr/bin/env python3
"""Send lab step 7: PREREG verdicts. Pooled validation (Jun-Oct 2026 corpus) + live holdout (Nov 4 on) vs CUR."""
import numpy as np, pandas as pd
import lab as L
from lab import OUT
from reality import check

if __name__ == "__main__":
    C, H = pd.read_pickle(f"{OUT}/corpus_rules.pkl"), pd.read_pickle(f"{OUT}/live_rules.pkl")
    short = lambda T: {k.split()[0]: v for k, v in T.items()}
    c, h = short(C), short(H); c["CUR"], h["CUR"] = C[[k for k in C if k.startswith("CUR")][0]], H["CUR current rule"]
    print("corpus rules:", list(C)); cols = ["slug", "y", "fclv"]; both = [k for k in c if k in h]
    end = min(h["CUR"].kickoff_ts.min(), 1e12); val = {k: c[k][(c[k].month >= "2026-06") & (c[k].kickoff_ts < end)] for k in c}
    s = lambda P: (P.y.mean() * 100, P.fclv.mean()) if len(P.dropna(subset=["y"])) else (np.nan, np.nan)
    base = [s(D["CUR"]) for D in ({"CUR": c["CUR"][c["CUR"].month < "2026-06"]}, val, h)]
    print(f"\n{'rule':6}{'dev':>8}{'val':>8}{'live':>8}   CLV val/live     beats CUR on ROI dev/val/live, CLV val/live")
    for k in both:
        r = [s(c[k][c[k].month < "2026-06"]), s(val[k]), s(h[k])]
        fl = [r[i][0] > base[i][0] for i in range(3)] + [r[i][1] > base[i][1] for i in (1, 2)]
        print(f"{k:6}{r[0][0]:+8.1f}{r[1][0]:+8.1f}{r[2][0]:+8.1f}   {r[1][1]:+.2f}/{r[2][1]:+.2f}   ", "".join("Y" if x else "-" for x in fl), "<- promising" if all(fl) else "")
    print("\nPooled val + live"); check({k: pd.concat([val[k][cols], h[k][cols]]) for k in both}, base="CUR", min_n=50)
    print("\n== CUR by size of the trader's bet"); P = c["CUR"]
    for nm, D in (("dev", P[P.month < "2026-06"]), ("val", val["CUR"]), ("live Nov 4 on", h["CUR"])):
        for lo, hi, l in ((0, 1e4, "<$10K"), (1e4, 5e4, "$10-50K"), (5e4, 1e12, "$50K+")):
            x = D[(D.stake >= lo) & (D.stake < hi)]
            if len(x) > 20:
                q = L.summary(x); print(f"  {nm:14}{l:9}{q['n']:5} {q['roi']:+6.1f} [{q['lo']:+.1f}, {q['hi']:+.1f}]")
