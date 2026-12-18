#!/usr/bin/env python3
"""Bake today's CFP prices into one shareable page.

    python3 brackets/mockup/build.py out.html

The page carries only our blended numbers, not any sportsbook's own quotes.
"""
import json
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))
import engine as E
import feeds
from tournaments import BY_ID

SEASON = [("College football", "now", ""), ("NFL playoffs", "January", "field"),
          ("Australian Open", "January", "draw"), ("March Madness", "March", "bracket"),
          ("NBA playoffs", "April", "field"), ("NHL playoffs", "April", "field"),
          ("French Open", "May", "draw"), ("Wimbledon", "June", "draw"),
          ("US Open tennis", "August", "draw"), ("MLB postseason", "September", "field")]


def local(iso):
    d = datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone()
    return f"{d:%a} {d:%b} {d.day}"


def data():
    s = feeds.build(BY_ID["cfp"])
    P = E.Pricer(s["layout"], s["field"], s["strength"], s["home"], s["ml"], s["results"])
    title = P.reach()[-1]
    lines = {f"{a}|{b}": {"p": m["p"], "when": local(m["start"]) if m["slug"] else ""}
             for (a, b), m in s["ml"].items()}
    for (a, b), (wa, wb) in s["results"].items():
        lines[f"{a}|{b}"] = {"p": 1 - 1e-9 if wa else 1e-9, "when": "final"}
    now = datetime.now().astimezone()
    stamp = f"{now:%B} {now.day}, {now.hour % 12 or 12}:{now:%M} {now:%p %Z}"
    how = (f"We blend Polymarket with {s['books']} sportsbooks and take out the house cut. Posted moneylines "
           "price the games that have them, including early lines on quarterfinals that may or may not "
           "happen. Every other matchup comes from one strength per team, fitted at once to the odds of "
           "reaching the semifinals, reaching the title game, and winning it all. "
           f"Prices are from {stamp}.")
    return {"rounds": [r["name"] for r in s["layout"].rounds], "home": s["home"], "field": s["field"],
            "teams": [{"id": t, "name": s["teams"][t]["short"], "seed": s["layout"].slots[i][1],
                       "color": s["teams"][t]["color"], "s": s["strength"][t], "title": title[t]}
                      for i, t in enumerate(s["field"]) if t],
            "lines": lines, "how": how,
            "season": [dict(zip(("name", "when", "kind"), x)) for x in SEASON]}, P


if __name__ == "__main__":
    d, _ = data()
    out = Path(sys.argv[1])
    blob = json.dumps(d).replace("<", "\\u003c")
    out.write_text((HERE / "template.html").read_text().replace("__DATA__", blob))
    print(out, len(out.read_bytes()) // 1024, "KB")
