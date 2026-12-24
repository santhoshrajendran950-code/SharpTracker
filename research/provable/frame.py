#!/usr/bin/env python3
"""Step 1a: the sampling frame = every closed gamma market tagged Games (100639) whose
event is a single game (league prefix + date slug) that kicked off before 2026-01-01.
Output: ~/nl-research/provable/frame.jsonl"""
import json, os, sys, time
from urllib.parse import urlencode
import pv

URL = "https://gamma-api.polymarket.com/markets/keyset?"
CUT = "2026-01-01T00:00:00Z"


def main():
    out = open(os.path.join(pv.OUT, "frame.jsonl"), "w")
    q = {"tag_id": 100639, "closed": "true", "limit": 500, "end_date_max": "2026-01-08T00:00:00Z"}
    cur, n, kept, pages = None, 0, 0, 0
    while True:
        d = pv.get(URL + urlencode(dict(q, **({"after_cursor": cur} if cur else {}))))
        if d is None:
            print("!! page failed at", n, "- frame PARTIAL", flush=True)
            break
        pages += 1
        for m in d.get("markets") or []:
            n += 1
            ev = (m.get("events") or [{}])[0]
            lg = pv.game_league(ev.get("slug"))
            kick = m.get("gameStartTime") or ev.get("startTime") or (pv.game_date(ev.get("slug")) or "") + "T12:00:00Z"
            kick = kick.replace(" ", "T").replace("+00", "Z")
            if not lg or not kick or kick >= CUT or not m.get("conditionId"):
                continue
            kept += 1
            out.write(json.dumps({"cid": m["conditionId"], "q": m.get("question"), "slug": m.get("slug"),
                                  "event": ev.get("slug"), "league": lg, "kick": kick,
                                  "smt": m.get("sportsMarketType"), "vol": m.get("volumeNum")}) + "\n")
        cur = d.get("next_cursor")
        if pages % 20 == 0:
            print(f"  {pages} pages, {n} markets seen, {kept} kept", flush=True)
        if not cur or not d.get("markets"):
            break
    print(f"done: {n} markets seen, {kept} in frame, {pv.STATS}")


if __name__ == "__main__":
    main()
