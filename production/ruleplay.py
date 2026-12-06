#!/usr/bin/env python3
"""
"Rule-based play" emails (Santhosh, 2026-11-04). EXP-034's rule on its own,
without the extra filters picks.py adds.

    python3 ruleplay.py --select rows.json outbox.json   # plays not yet sent
    python3 ruleplay.py --sent KEY outbox.json           # record one as sent

THE RULE: >=2 wallets on a side, each a v4 sharp with >3% hold and >2x its own
career median (check.mark_xgate), and no v4 sharp on the other side. That is the
`live` row in shadow.py. No conviction bar or price window. Since 2026-12-06 (EXP-040) a side whose
largest sharp's line is moving away is not sent.

TITLES: one email per play, under the strongest title it meets.
    "Rule-based_play + conv>=70"  the largest sharp on the side has conv >= 70
    "Rule-based play"             otherwise

A live position has no entry time, so the backtest's "first sharp" cannot be
identified here; the largest stake stands in for it, as in shadow.log().

DIFFERENCES FROM THE BACKTEST, so the two are not read as the same thing: hold
and P/L are lifetime leaderboard figures (backtest: 90-day realised), history
needs 20 wagers (backtest: 10), and a "side" spans all of a game's lines via
check._lean (backtest: one exact market).

alert.sh sends each outbox entry and records it only after the send succeeds, so
a failed send retries on the next run. ruleplay.jsonl is the sent ledger and the
forward test. PRIVATE: it carries usernames, same footing as signals.jsonl.
"""
import json, os, re, sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import check as chk
import shadow

LEDGER = os.path.join(HERE, "ruleplay.jsonl")
MIN_CONV = 70.0
TITLE = "Rule-based play"
TITLE_CONV = "Rule-based_play + conv>=70"
_SOCCER = re.compile(r"^Will .+ (win|end in a draw)", re.I)
_PERIOD = re.compile(r"^(\dH|\dQ)\s|\b(1st|2nd|first|second) half\b", re.I)


def is_main(h):
    """Moneyline, spread or game total only, as the backtest measured. _lean files
    a player's "Points O/U" under `total`, so it cannot make this call."""
    m, g = (h.get("market") or "").strip(), (h.get("game") or "").strip()
    if _PERIOD.search(m):
        return False
    return (m == g or m.startswith("Spread:") or m.startswith(f"{g}: O/U")
            or bool(_SOCCER.match(m)))


def plays(rows, now):
    """Sides that fire the rule -> {(slug, group, token): [rows on that side]}."""
    clean = [h for h in rows if is_main(h) and shadow._clean(h, now)]
    return shadow._fire(clean, lambda h: bool(h.get("xg_ok")) and shadow._v4(h), 1, shadow._v4)


def key_of(k):
    return "|".join(str(x) for x in k)


def sent_keys():
    try:
        return {json.loads(l)["key"] for l in open(LEDGER) if l.strip()}
    except FileNotFoundError:
        return set()


def render(hs, lead, title, pick):
    st = shadow._start(lead).astimezone()
    now_px = lead.get("now") or 0
    lines = [title, "",
             f"{pick} — {lead.get('game')} ({lead.get('league')})",
             f"Starts {st:%a %-I:%M %p %Z} · market now {chk.am(now_px)} ({now_px * 100:.0f}¢) "
             "· Polymarket reference, shop your book",
             f"Skip if worse than {chk.am(min(now_px + chk.MAX_CHASE, 0.97))}" if 0 < now_px < 1 else "", "",
             f"Sharps on this side ({len({h['wallet'] for h in hs})}):"]
    for h in sorted(hs, key=lambda x: -(x.get("stake") or 0)):
        lines.append(f"  {h.get('user')}: ${h.get('stake') or 0:,.0f} on {h.get('market')} "
                     f"at {chk.am(h.get('entry'))} · {h.get('vs_hist') or 0:.1f}x career median "
                     f"· {h.get('hold') or 0:.1f}% hold · conv {h.get('conv') or 0:.0f}")
    bt = ("+11.29% on 160 plays, 90% range -1.0% to +23.7%" if title == TITLE_CONV
          else "+8.78% on 171 plays, 90% range -3.2% to +21.2%")
    lines += ["", f"Unproven: backtest Sep 2025 to Oct 2026 returned {bt}, which includes zero,",
              "and the rule has no live record yet.",
              "Informational only — what anonymous traders hold. Not advice."]
    return "\n".join(lines) + "\n"


def select(rows_path, out_path):
    now = datetime.now(timezone.utc)
    rows = json.load(open(rows_path))
    seen, out = sent_keys(), []
    import picks as PK
    for k, hs in plays(rows, now).items():
        key = key_of(k)
        if key in seen:
            continue
        lead = max(hs, key=lambda h: h.get("stake") or 0)
        if getattr(chk, "LINEMOVE_VETO", False) and lead.get("move_tier") == "away":
            continue          # EXP-040: not sent; it can still fire if the line turns
        title = TITLE_CONV if (lead.get("conv") or 0) >= MIN_CONV else TITLE
        try:
            pick = PK.settle_pick_text(lead)
        except Exception:
            pick = lead.get("side")
        out.append({"key": key, "subject": title, "body": render(hs, lead, title, pick),
                    "record": {"slug": k[0], "group": k[1], "token": k[2], "title": title,
                               "pick": pick, "league": lead.get("league"), "game": lead.get("game"),
                               "market": lead.get("market"), "side": lead.get("side"),
                               "start": shadow._start(lead).isoformat(), "entry": lead.get("entry"),
                               "now": lead.get("now"), "conv": lead.get("conv"),
                               "n": len({h["wallet"] for h in hs}),
                               "users": sorted({h.get("user") for h in hs}),
                               "sharps": [{"user": h.get("user"), "hold": h.get("hold"),
                                           "stake": h.get("stake")}
                                          for h in sorted(hs, key=lambda x: -(x.get("stake") or 0))]}})
    with open(out_path, "w") as f:
        json.dump(out, f)
    return len(out)


def mark_sent(key, out_path):
    for e in json.load(open(out_path)):
        if e["key"] == key:
            rec = dict(e["record"], key=key, sent_at=datetime.now(timezone.utc).isoformat())
            with open(LEDGER, "a") as f:
                f.write(json.dumps(rec) + "\n")
            return True
    return False


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["--select"]:
        print(select(a[1], a[2]))
    elif a[:1] == ["--sent"]:
        sys.exit(0 if mark_sent(a[1], a[2]) else 1)
    else:
        print(__doc__)
        sys.exit(2)
