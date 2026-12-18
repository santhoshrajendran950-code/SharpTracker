#!/usr/bin/env python3
"""Send lab step 2: every play in every Sharp Alert email, parsed from alert.log.
Writes ~/nl-research/sendlab/sends.json (PRIVATE). An email only counts as sent if
the log has its 'emailed N play(s)' line; N is checked against the parsed plays."""
import json, os, re
from datetime import datetime, timedelta

LIVE, OUT = os.path.expanduser("~/.nightly-line"), os.path.expanduser("~/nl-research/sendlab")
HEAD = re.compile(r"^\[(\d+)\] \$([\d,]+) on (.+?)  ([+-][\d,]+|—)\s*$")
GAME = re.compile(r"^     (\S+) · (.*) · \d+:\d\d [AP]M \(in (-?\d+)h(-?\d+)m\)")
WHO = re.compile(r"^     (.*) #(\d+|None) · (-?[\d.]+)% hold · (-?)\$([\d.,]+)(M|K)? lifetime")
TZ = {"EDT": -4, "EST": -5, "CDT": -5, "CST": -6, "MDT": -6, "MST": -7, "PDT": -7, "PST": -8}


def stamp(s):
    d, t, z = s.split()
    return int((datetime.fromisoformat(f"{d}T{t}+00:00") - timedelta(hours=TZ[z])).timestamp())


def main():
    L = open(os.path.join(LIVE, "alert.log"), errors="replace").read().split("\n")
    runs, cur, play = [], None, None
    for l in L:
        if l.startswith("FIRED at "):
            cur = {"t": stamp(l[9:].strip()), "plays": [], "held": 0, "sent": None}
            runs.append(cur); play = None
            continue
        if cur is None:
            continue
        m = HEAD.match(l)
        if m:
            o = m[4].replace(",", "")
            o = None if o == "—" else int(o)
            play = {"t": cur["t"], "conv": int(m[1]), "stake": float(m[2].replace(",", "")), "side": m[3],
                    "entry": None if o is None else (-o / (100 - o) if o < 0 else 100 / (100 + o)), "n": 0}
            cur["plays"].append(play)
            continue
        if l.startswith("WITHHELD"):
            play = None
        if re.match(r"^  \[\d+\] \$", l):
            cur["held"] += 1
        if play is not None and l.startswith("     "):
            play["n"] += 1
            g = GAME.match(l); w = WHO.match(l)
            if play["n"] == 1 and g:
                play.update(league=g[1], game=g[2], lead_min=int(g[3]) * 60 + int(g[4]))
            elif play["n"] == 2:
                play["market"] = l.strip()
            elif w:
                mult = {"M": 1e6, "K": 1e3}.get(w[6], 1)
                play.update(user=w[1], hold=float(w[3]), pnl=float(w[5].replace(",", "")) * mult * (-1 if w[4] else 1))
            elif ">>" in l:
                play["tags"] = l.split(">>", 1)[1].strip()
        m = re.match(r"^\[(.*?)\] emailed (\d+) play", l)
        if m:
            cur["sent"] = int(m[2]); cur["sent_t"] = stamp(m[1]); cur = None
    ok = [r for r in runs if r["sent"] is not None]
    P = [p for r in ok for p in r["plays"]]
    print(f"{len(runs)} fired, {len(ok)} confirmed emailed; {sum(len(r['plays']) for r in runs)} plays, {len(P)} in confirmed emails")
    print("emails whose count disagrees with the parse:", sum(r["sent"] != len(r["plays"]) for r in ok))
    print("missing market/user:", sum("market" not in p for p in P), sum("user" not in p for p in P))
    json.dump(P, open(os.path.join(OUT, "sends.json"), "w"))


if __name__ == "__main__":
    main()
