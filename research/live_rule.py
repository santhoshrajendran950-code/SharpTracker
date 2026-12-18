#!/usr/bin/env python3
"""The research corpus, measured with the rule that actually publishes.

    python3 live_rule.py [--root ~/nl-research/windows] [--league NFL] [--strict-thin]
                         [--since 2026-01-01] [--until 2026-12-31]

Every research result before this script used its own rule on a frozen gate
(see lib/live_rules.py and the 2026-10-27 rules audit). This one replays the
live chain: check.passes (board), the Sharp Alert email set, and picks.qualifies
+ picks.scan (the X picks), all imported from the live code. Use it as the
reference line in any new experiment: "the live rule did X on this corpus; my
change does Y".

Output, in order:
  1. which live files were used (hashes) and what the corpus could not apply
  2. the pick waterfall: how many board rows each live gate removed
  3. board / email / pick results graded at the follower price (T-60 + vig),
     with the sharp's entry alongside as reference
  4. picks with and without the line-move gate (audit D7)
"""
import glob, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lib"))
import live_rules as LR


def arg(a, k, d=None):
    return a[a.index(k) + 1] if k in a else d


def load(root):
    """Every bt_scored.jsonl under root, deduped as xrule.load() and
    wallethist.build() do, with each window's prior.json for the 30-day record."""
    fs = sorted(glob.glob(os.path.join(root, "*", "*", "bt_scored.jsonl")))
    fs += sorted(glob.glob(os.path.join(root, "20*", "bt_scored.jsonl")))
    fs = [f for f in fs if "/_" not in f.replace(root, "")]     # _partialscope, _prebackfill
    rows, seen, priors = [], set(), {}
    for f in fs:
        d = os.path.dirname(f)
        pp = os.path.join(d, "prior.json")
        pr = json.load(open(pp)) if os.path.exists(pp) else {}
        for line in open(f):
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except ValueError:
                continue
            k = (r.get("wallet"), r.get("slug"), r.get("asset"), r.get("t_ts"))
            if k in seen:
                continue
            seen.add(k)
            pw = pr.get(r.get("wallet")) or {}
            if r.get("prior_vol") is None and pw.get("vol") is not None:
                r["prior_vol"] = pw["vol"]
            m30 = pw.get("m30")
            if m30:
                r["m30_pnl"], r["m30_vol"] = m30.get("pnl"), m30.get("vol")
            r["_window"] = os.path.relpath(d, root)
            rows.append(r)
    return rows, len(fs)


def line(name, s):
    if not s.get("n"):
        return f"  {name:34} 0 plays"
    clv = f"{s['signal_clv']:+.2f}" if s.get("signal_clv") is not None else "  n/a"
    ci = f"[{s['lo']:+6.1f}, {s['hi']:+6.1f}]" if s.get("lo") is not None else " " * 16
    return (f"  {name:34} {s['n']:>5} plays {s['games']:>5} games "
            f"{s['won']}-{s['n'] - s['won']:<8} ROI {s['roi']:>+7.2f}% {ci}  "
            f"signal CLV {clv}  {s['per_day']:.1f}/day")


def main():
    a = sys.argv[1:]
    root = os.path.expanduser(arg(a, "--root", "~/nl-research/windows"))
    rows, nf = load(root)
    lg = arg(a, "--league")
    since, until = arg(a, "--since"), arg(a, "--until")
    L = LR.Live.get()
    LR.annotate(rows, L, strict_thin="--strict-thin" in a)
    if lg:
        rows = [r for r in rows if (r.get("league") or "").upper() == lg.upper()]
    if since or until:
        rows = [r for r in rows if (not since or LR._day(r) >= since) and (not until or LR._day(r) <= until)]

    print(f"LIVE RULES from {L.dir}")
    print("  " + " · ".join(f"{k} {v}" for k, v in L.hashes.items()))
    cov = LR.coverage(rows)
    print(f"corpus {root}: {nf} windows · {cov['rows']:,} rows · {cov['board']:,} on the board · "
          f"{cov['career_trusted']:,} with a trusted career median · "
          f"{cov['off_slate']:,} on games the live slate does not carry")
    if cov["board_thin_unknown"]:
        how = "FAILED CLOSED (--strict-thin)" if "--strict-thin" in a else "NOT APPLIED"
        print(f"  !! thin/cold {how} on {cov['board_thin_unknown']:,} of {cov['board']:,} board rows: "
              f"their window's prior.json has no m30. Run hist_prior.py <window> --backfill-m30 --gate-only")
    print("  graded at the T-60 price + 1.5 pts (follower); entry ROI is the sharp's own fill, reference only")
    print("  T-60 snapshot only (no final-hour money) · 90-day realised prior stands in for lifetime P/L\n")

    plays, wf = LR.picks(rows, L)
    print("PICK WATERFALL (board rows removed at each live step, in order)")
    for k, v in wf.items():
        if v or k == "PICKS":
            print(f"  {k:44} {v:>7,}")

    board = [r for r in rows if r.get("board") and (r.get("t_ts") or 0) < (r.get("kickoff_ts") or 0)]
    mail = LR.emails(rows, L)
    print("\nRESULTS                                       (follower price)")
    print(line("board (check.passes)", LR.summary(board)))
    print(line("Sharp Alert emails", LR.summary(mail)))
    print(line("X picks (live rule)", LR.summary(plays)))
    for t in ("core", "rest"):
        print(line(f"  {t}", LR.summary([p for p in plays if p["tier"] == t])))
    print("\n  at the sharp's entry (reference)")
    print(line("X picks (live rule)", LR.summary(plays, at="entry")))

    print("\n  X picks by league")
    for lg_ in sorted({p.get("league") for p in plays}):
        print(line(f"  {lg_}", LR.summary([p for p in plays if p.get("league") == lg_])))

    off, _ = LR.picks(rows, L, linemove_gate=False)
    print("\nLINE-MOVE GATE (D7)")
    print(line("picks with the gate (live)", LR.summary(plays)))
    print(line("picks without it", LR.summary(off)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
