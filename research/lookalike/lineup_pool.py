#!/usr/bin/env python3
"""Pool C: bettors who trade getsonbase's leagues in the last two hours before kickoff.
Random sample of games (seed 45) Oct 1 - Dec 20 2026 in his leagues, every trade on each
game's moneyline + spread/total markets (all pages). Output (PRIVATE):
~/nl-research/getsonbase/lineup_frame.json, lineup_trades.jsonl"""
import json, os, random, re, sys
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "provable"))
import pv
from cotrade import pull

D = os.path.expanduser("~/nl-research/getsonbase")
LEAGUES = ["bra", "brco", "chi1", "col1", "mls", "elc", "itsb", "fr2", "por", "bel1", "gre1", "unl", "ucl"]
PER_LEAGUE = 25

if __name__ == "__main__":
    tags = {x["sport"]: x["tags"].split(",")[-1] for x in json.load(open(os.path.join(pv.OUT, "raw", "sports.json")))}
    frame = []
    for lg in LEAGUES:
        ev, off = [], 0
        while True:
            d = pv.get("https://gamma-api.polymarket.com/events?" + urlencode(dict(tag_id=tags[lg], closed="true", limit=50, offset=off,
                       start_date_min="2026-09-01T00:00:00Z")))
            if not d:
                break
            ev += d; off += 50
            if len(d) < 50:
                break
        games = {}
        for e in ev:
            s = e["slug"]; base = s.replace("-more-markets", "")
            if not re.fullmatch(r".*-20\d\d-\d\d-\d\d", base) or pv.game_league(base) != lg:
                continue
            kt = e.get("startTime")
            if not kt or not ("2026-10-01" <= kt[:10] <= "2026-12-20"):
                continue
            g = games.setdefault(base, {"game": base, "league": lg, "kick": kt, "cids": []})
            g["cids"] += [m["conditionId"] for m in e.get("markets", []) if m.get("conditionId")]
        pick = sorted(games)
        random.Random(45).shuffle(pick)
        frame += [games[k] for k in pick[:PER_LEAGUE]]
        print(lg, len(games), "games", flush=True)
    json.dump(frame, open(os.path.join(D, "lineup_frame.json"), "w"))
    cids = [(g["game"], c) for g in frame for c in g["cids"]]
    print(len(frame), "games", len(cids), "markets", flush=True)
    done = set()
    p = os.path.join(D, "lineup_trades.jsonl")
    if os.path.exists(p):
        done = {json.loads(l)["cid"] for l in open(p)}
    with open(p, "a") as f, ThreadPoolExecutor(5) as ex:
        for i, (cid, rows, st) in enumerate(ex.map(pull, [c for _, c in cids if c not in done]), 1):
            f.write(json.dumps({"cid": cid, "status": st, "rows": rows}) + "\n")
            if i % 200 == 0:
                print(i, pv.STATS, flush=True)
    print("done", pv.STATS)
