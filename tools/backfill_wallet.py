#!/usr/bin/env python3
"""
One-time (re-runnable) backfill: add the full proxy `wallet` to signals.jsonl
rows logged before 2026-12-06, when the ledger keyed traders on a shortened
display name. Two shorteners (20 chars in check.py, 22 in scan.py and others)
split one wallet into two names, and nothing stored the address.

Names are mapped through wallethist.json (wallet -> full username), both old
cuts of each name, the 10-char address prefix, and any later row that already
carries both `user` and `wallet`. A name is filled only when it maps to exactly
ONE wallet; ambiguous and unknown names are left alone and listed. Rows that
already have a wallet are never changed. Re-run after a few days of new rows to
pick up names wallethist does not know.

    python3 tools/backfill_wallet.py                 # dry run: coverage only
    python3 tools/backfill_wallet.py --write         # rewrite, with a backup
    python3 tools/backfill_wallet.py --live DIR ...  # another ~/.nightly-line

--write keeps signals.jsonl.bak-walletfill-<UTC stamp> beside the ledger and
re-reads the file just before swapping it in, carrying over any lines a job
appended in the meantime. Safest run: outside alert hours (after 23:00).
Stdlib only, python 3.9.
"""
import json, os, sys
from collections import Counter, defaultdict
from datetime import datetime, timezone

ELL = "…"


def cut(n, w, keep):
    if not n or n.lower().startswith("0x"):
        return (w or n or "")[:10] + ELL
    return n if len(n) <= keep else n[:keep - 1] + ELL


def build_map(live, rows):
    names = defaultdict(set)
    try:
        wh = json.load(open(os.path.join(live, "wallethist.json"))).get("wallets", {})
    except (OSError, ValueError):
        wh = {}
    for w, v in wh.items():
        n = (v or {}).get("user")
        for k in {n, cut(n, w, 20), cut(n, w, 22), w[:10] + ELL}:
            if k:
                names[k].add(w)
    for r in rows:
        if r.get("wallet") and r.get("user"):
            names[r["user"]].add(r["wallet"])
    return names


def fill(rows, names):
    done, left = 0, Counter()
    for r in rows:
        if r.get("wallet") or not r.get("user"):
            continue
        ws = names.get(r["user"], set())
        if len(ws) == 1:
            r["wallet"] = next(iter(ws)); done += 1
        else:
            left[(r["user"], "ambiguous" if ws else "unknown")] += 1
    return done, left


def read(path):
    with open(path) as f:
        lines = f.readlines()
    rows = []
    for ln in lines:
        try:
            rows.append(json.loads(ln))
        except ValueError:
            rows.append(ln)          # keep anything unparseable verbatim
    return lines, rows


def dump(r):
    return r if isinstance(r, str) else json.dumps(r) + "\n"


def main():
    a = sys.argv[1:]
    live = os.path.expanduser(a[a.index("--live") + 1] if "--live" in a else "~/.nightly-line")
    path = os.path.join(live, "signals.jsonl")
    lines, rows = read(path)
    objs = [r for r in rows if isinstance(r, dict)]
    names = build_map(live, objs)
    had = sum(1 for r in objs if r.get("wallet"))
    done, left = fill(objs, names)
    n = len(objs)
    print(f"{path}: {n} rows · already had wallet {had} · filled {done} · "
          f"left {n - had - done} ({100 * (had + done) / max(n, 1):.1f}% keyed by wallet)")
    for (u, why), c in left.most_common(15):
        print(f"  {why:9} {c:5}  {u}")
    if "--write" not in a:
        print("dry run — nothing written (add --write)")
        return 0
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    bak = f"{path}.bak-walletfill-{stamp}"
    tmp = path + ".walletfill.tmp"
    with open(bak, "w") as f:
        f.writelines(lines)
    with open(tmp, "w") as f:
        f.writelines(dump(r) for r in rows)
        now_lines, now_rows = read(path)               # lines appended since we read
        extra = [r for r in now_rows[len(lines):]]
        if extra:
            fill([r for r in extra if isinstance(r, dict)], names)
            f.writelines(dump(r) for r in extra)
    os.replace(tmp, path)
    print(f"wrote {path} (+{len(extra)} appended meanwhile) · backup {bak}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
