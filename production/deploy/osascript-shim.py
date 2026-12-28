#!/usr/bin/env python3
"""
Stand-in for macOS /usr/bin/osascript on the Linux server. install.sh puts it at
/usr/bin/osascript, so the scripts' Mac pop-ups need no edits:

    /usr/bin/osascript -e 'display notification "MSG" with title "TITLE" ...'

On the Mac a pop-up appears and is gone. Here, the ones worth seeing become an
email (deploy/mailer.py, recipient MAIL_TO): every failure, plus the titles in
NOTIFY_TITLES. Pop-ups whose content the job already emails (Sharp Alert,
Catalyst, the watchdog) are skipped, so nothing arrives twice. The same
title+message is sent at most once per NOTIFY_QUIET_MIN minutes (default 60).
Always exits 0: a notice must never fail the job that raised it.
"""
import json
import os
import re
import subprocess
import sys
import time

APP = os.environ.get("NIGHTLY_APP", "/opt/nightly-line")
STATE = os.path.join(APP, ".notify-state.json")
TITLES = [t.strip() for t in os.environ.get(
    "NOTIFY_TITLES", "Kch-Temp tail,Big tennis play,Nightly Line").split(",") if t.strip()]
QUIET = 60 * int(os.environ.get("NOTIFY_QUIET_MIN", "60"))
FAIL = re.compile(r"fail|blocked|error", re.I)


def parse(script):
    m = re.search(r'display notification\s+"((?:[^"\\]|\\.)*)"', script)
    t = re.search(r'with title\s+"((?:[^"\\]|\\.)*)"', script)
    unq = lambda s: s.replace('\\"', '"').replace("\\\\", "\\")
    return (unq(t.group(1)) if t else "Nightly Line"), (unq(m.group(1)) if m else "")


def wanted(title, msg):
    return bool(FAIL.search(msg) or FAIL.search(title) or title in TITLES)


def main():
    a = sys.argv[1:]
    script = " ".join(a[a.index("-e") + 1:a.index("-e") + 2]) if "-e" in a else " ".join(a)
    title, msg = parse(script)
    if not msg or not wanted(title, msg):
        return
    key = f"{title}|{msg}"
    now = time.time()
    try:
        state = json.load(open(STATE))
    except (OSError, ValueError):
        state = {}
    state = {k: v for k, v in state.items() if now - v < QUIET}
    if key in state:
        return
    r = subprocess.run([sys.executable, os.path.join(APP, "deploy", "mailer.py"),
                        f"[{title}] {msg[:120]}"],
                       input=f"{title}\n\n{msg}\n\n(sent from the server in place of a Mac notification)\n",
                       text=True, capture_output=True, timeout=120)
    if r.returncode == 0:
        state[key] = now
        try:
            with open(STATE, "w") as f:
                json.dump(state, f)
        except OSError:
            pass


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
