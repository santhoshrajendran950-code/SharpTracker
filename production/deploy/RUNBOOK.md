# RUNBOOK — move everything off the Mac

Updated 2026-12-28. The goal changed from October's plan: **every** job moves,
the private ledger jobs and the getsonbase watcher included, so the laptop can
stay shut. The Mac becomes the place code is edited, nothing more.

What runs on the server (systemd timers in `deploy/systemd/`, New York time):

| Group | Units |
| --- | --- |
| Board, picks, alerts | picks · alert · catalyst · windows · morningscan · picksresults · discover · linearchive |
| X boards | xboard (18 waves) · xboardmlb |
| Health | watchdog (+ healthchecks.io ping) |
| Alerts | followwatch (getsonbase, every minute) |
| Weekly | rescan (Mon) · settle (Sun 23:59) · weeksheet (Mon 08:00) · weekpost (Mon 15:00) |
| Ledgers | dayledger (10:30) · placesettle (06:50) |
| Novig | tail · place · novigdepth · tennis |
| Research | wallethist (04:30, reads /opt/nl-research) |

What the server does differently from the Mac:

* **Mail** goes through `deploy/mailer.py` (SMTP or Resend, settings from the env
  file). There is no claude CLI, so the old Claude + Gmail path never runs.
* **Weekly sheet**: no Drive connector. `settle.refresh_sheet` saves
  `sheets/<week>.csv` (mode 600) and, if `SHEET_EMAIL_TO` is set to one address,
  mails it there. Patch: `server-patches/settle.patch`.
* **weekpost** mails through mailer.py. Patch: `server-patches/weekpost.patch`.
* **Novig key ids** come from the env file (`NOVIG_*_KEY_ID[_PAPER]`); the PEM
  files come across with the copy. Patch: `server-patches/novig.patch`.
* **Mac pop-ups**: `/usr/bin/osascript` is `deploy/osascript-shim.py`. Failures and
  the titles in `NOTIFY_TITLES` become emails; the ones a job already emails
  (Sharp Alert, Catalyst, watchdog) are dropped. Same notice at most once an hour.
* `~/.nightly-line` and `~/nl-research` are links in `/home/nightly` to
  `/opt/nightly-line` and `/opt/nl-research`, so paths in the code work unchanged.

The patches are applied to the server's copy by `push-to-server.sh`. The same
changes are in this repo's `production/*.py`, but the Mac's live files are not
changed by any of this.

----------------------------------------------------------------------------------
## 0. Reachability test (before anything else)
Rent the server (step 1), log in, and run:

    for u in https://data-api.polymarket.com/v2/trades?limit=1 https://gamma-api.polymarket.com/events?limit=1 \
             https://clob.polymarket.com/ https://api.the-odds-api.com/v4/sports https://api.x.com/2/tweets \
             https://smtp.gmail.com https://hc-ping.com/; do
      printf '%-55s %s\n' "$u" "$(curl -s -o /dev/null -m 15 -w '%{http_code}' "$u")"; done

200/401/404/405 = reachable. 403/451/000 on a Polymarket line = region blocked:
delete the server, try another region. (smtp.gmail.com prints 000 over https; test
mail in step 6 instead.)

## 1. Server
Hetzner Cloud CX33 (4 vCPU, 8 GB, 80 GB) in Germany, Ubuntu 24.04, SSH key
`~/.ssh/sharptracker` (make it with `ssh-keygen -t ed25519 -f ~/.ssh/sharptracker`).
US sites offer only the CPX line. Firewall: inbound TCP 22 only.

## 2. Accounts
Gmail app password (Google Account > Security > App passwords) or Resend.
healthchecks.io check: cron `*/15 9-23 * * *`, America/New_York, grace 20 min.

## 3. Copy (ON THE MAC, from this repo)
    production/deploy/push-to-server.sh SERVER_IP

Copies ~/.nightly-line (live code, state, ledgers, .anon-salt, Novig PEMs) and
~/nl-research (10 GB), lays deploy/ over it, applies the patches.

## 4. Env file (ON THE SERVER, by Santhosh)
    cp /opt/nightly-line/deploy/nightly-line.env.example /opt/nightly-line/deploy/nightly-line.env
    nano /opt/nightly-line/deploy/nightly-line.env      # keep DRY_RUN=1

Mac values, one per command, in the Mac's Terminal (never through chat):

    security find-generic-password -s the-odds-api   -a odds          -w   # ODDS_API_KEY
    security find-generic-password -s nightly-line-x -a api_key       -w   # X_API_KEY
    security find-generic-password -s nightly-line-x -a api_secret    -w   # X_API_SECRET
    security find-generic-password -s nightly-line-x -a access_token  -w   # X_ACCESS_TOKEN
    security find-generic-password -s nightly-line-x -a access_secret -w   # X_ACCESS_SECRET
    security find-generic-password -s novig -a key-id             -w       # NOVIG_KEY_ID
    security find-generic-password -s novig -a key-id-paper       -w       # NOVIG_KEY_ID_PAPER
    security find-generic-password -s novig -a trade-key-id-paper -w       # NOVIG_TRADE_KEY_ID_PAPER
    security find-generic-password -s novig -a mgmt-key-id-paper  -w       # NOVIG_MGMT_KEY_ID_PAPER

FOLLOW_EMAIL_TO and MAIL_TO: the addresses the Mac uses today (the followwatch
plist and the alert scripts). No comment after a value on the same line.

## 5. Install (ON THE SERVER)
    sudo bash /opt/nightly-line/deploy/install.sh

## 6. Verify — one DRY_RUN day
    cd /opt/nightly-line
    sudo -u nightly bash -c 'set -a; . deploy/nightly-line.env; echo test | python3 deploy/mailer.py "SharpTracker test"'
    sudo -u nightly bash -c 'set -a; . deploy/nightly-line.env; python3 oddskey.py'
    sudo -u nightly bash -c 'set -a; . deploy/nightly-line.env; python3 -c "import novig; print(novig.status())"'
    systemctl list-timers --no-pager | grep nightly-line     # every unit has a NEXT time
    sudo systemctl start nightly-line-watchdog.service       # healthchecks.io shows a ping
    journalctl -u 'nightly-line-*' -p err --since today --no-pager

The Mac keeps running meanwhile. Compare the server's picks.log to the Mac's.
followwatch runs too: expect each getsonbase bet emailed twice during the test day.

## 7. Cutover (inside ~10 minutes, in this order)
a. ON THE MAC — stop every job:

       for f in ~/Library/LaunchAgents/com.nightlyline.*.plist; do launchctl unload "$f"; done
       launchctl list | grep nightlyline        # nothing

b. ON THE MAC — final state: `production/deploy/push-to-server.sh SERVER_IP --state`
c. ON THE SERVER — go live:

       sed -i 's/^DRY_RUN=.*/DRY_RUN=0/' /opt/nightly-line/deploy/nightly-line.env
       touch /opt/nightly-line/.LIVE && chown -R nightly:nightly /opt/nightly-line

One machine at a time, or every pick posts twice.

## 8. Operate
* Code changes: edit and test on the Mac, then `push-to-server.sh SERVER_IP --code`
  (only *.py and *.sh; never state). `systemctl daemon-reload` if a unit changed
  (re-run install.sh).
* Manual board: `ssh root@SERVER_IP 'cd /opt/nightly-line && sudo -u nightly python3 bigboard.py --wide'`.
* Health: `systemctl list-timers | grep nightly` · `tail -f /opt/nightly-line/picks.log`.
* Rollback: `systemctl disable --now 'nightly-line-*'` on the server, `launchctl load`
  the Mac plists, copy picks.jsonl / signals.jsonl / bets.jsonl back.
