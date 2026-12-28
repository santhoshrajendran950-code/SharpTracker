#!/usr/bin/env python3
"""Pull position histories (EXP-044 history.one) for a JSON list of wallets into ~/nl-research/getsonbase/hist."""
import json, os, sys
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "provable"))
import history, pv
history.HD = os.path.expanduser("~/nl-research/getsonbase/hist")
W = json.load(open(sys.argv[1]))
with ThreadPoolExecutor(4) as ex:
    for i, (w, o) in enumerate(ex.map(history.one, W), 1):
        print(i, w[:8], "skip" if o is None else {k: o[k]["n_all"] for k in ("CLOSED", "OPEN")}, flush=True)
print("done", pv.STATS)
