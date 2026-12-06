#!/bin/bash
# Away-from-laptop watcher: emails when a NEW play scoring >= THRESHOLD appears
# on any upcoming game, across every league in check.py.
#
# check.py --alert prints nothing at all unless something new qualifies, so
# "output is non-empty" is the whole trigger condition. State lives in
# check-alert-snapshot.json, separate from manual `check.py` runs, so checking
# by hand never swallows an alert.

cd "$(dirname "$0")" || exit 1

# Only EMAIL_TO is visible on the message. Everyone in EMAIL_BCC is blind-copied,
# so recipients never see each other's addresses.
EMAIL_TO="YOUR_EMAIL@example.com"
EMAIL_BCC="BCC_RECIPIENT_1@example.com,BCC_RECIPIENT_2@example.com,BCC_RECIPIENT_3@example.com"
THRESHOLD=${ALERT_THRESHOLD:-65}   # v3 band 60-69 is break-even in both windows; 65 = its upper half, informational only
ACTIVE_FROM=8          # local hour; outside this window there is nothing to bet
ACTIVE_TO=23
. "$(dirname "$0")/sendmail.sh"
LOG="alert.log"

HOUR=$(date '+%-H')
if [ "$HOUR" -lt "$ACTIVE_FROM" ] || [ "$HOUR" -ge "$ACTIVE_TO" ]; then
  exit 0
fi

PLAYS=/tmp/.sharp-plays.json
rm -f "$PLAYS"
# --hours: a rolling window, not "what is left today". Until 2026-10-21 the
# horizon was clamped to local midnight, so the 11pm run looked one hour ahead
# and money going down tonight on tomorrow's slate reached no inbox.
HOURS=${ALERT_HOURS:-36}
RULEROWS=/tmp/.ruleplay-rows.json
RULEBOX=/tmp/.ruleplay-outbox.json
RULEBODY=/tmp/.ruleplay-body.txt
rm -f "$RULEROWS" "$RULEBOX"
OUT=$(/usr/bin/python3 check.py --alert "$THRESHOLD" --hours "$HOURS" --alert-json "$PLAYS" --rule-json "$RULEROWS" 2>&1)
CODE=$?

if [ $CODE -ne 0 ]; then
  echo "[$(date '+%F %T %Z')] check failed (exit $CODE): $(echo "$OUT" | head -1)" >> "$LOG"
  /usr/bin/osascript -e "display notification \"alert scan failed (exit $CODE)\" with title \"Sharp Alert\"" 2>/dev/null
  exit $CODE
fi

# Rule-based plays (ruleplay.py, 2026-11-04): separate emails, same recipients.
# Runs before the "nothing new" exit below, because a rule play can fire on a run
# with no new alert. One failing send is logged and retried next run.
if [ -s "$RULEROWS" ]; then
  N=$(/usr/bin/python3 ruleplay.py --select "$RULEROWS" "$RULEBOX" 2>>"$LOG" | tail -1)
  case "$N" in ''|*[!0-9]*) echo "[$(date '+%F %T %Z')] ruleplay select failed" >> "$LOG"; N=0 ;; esac
  i=0
  while [ "$i" -lt "$N" ]; do
    RKEY=$(/usr/bin/python3 -c "import json;print(json.load(open('$RULEBOX'))[$i]['key'])")
    RSUBJ=$(/usr/bin/python3 -c "import json;print(json.load(open('$RULEBOX'))[$i]['subject'])")
    /usr/bin/python3 -c "import json;open('$RULEBODY','w').write(json.load(open('$RULEBOX'))[$i]['body'])"
    if send_mail "$RSUBJ" "$RULEBODY" "$EMAIL_TO" "$EMAIL_BCC"; then
      /usr/bin/python3 ruleplay.py --sent "$RKEY" "$RULEBOX" 2>>"$LOG"
      echo "[$(date '+%F %T %Z')] emailed '$RSUBJ': $RKEY" >> "$LOG"
    fi
    i=$((i+1))
  done
fi
rm -f "$RULEROWS" "$RULEBOX" "$RULEBODY"

if [ -z "$OUT" ]; then
  echo "[$(date '+%F %T %Z')] nothing new >= $THRESHOLD" >> "$LOG"
  exit 0
fi

printf '%s\n' "$OUT" > alert-body.txt
COUNT=$(head -1 alert-body.txt | awk '{print $1}')

# The full board is NOT appended here any more. An alert answers "what is new",
# and burying one new play under a 14-row board made the answer harder to find —
# especially in Discord, where it cost a second message chunk. The whole board
# now has its own scheduled slots: weekdays 5:30pm and the weekend football
# waves, both via run-slateboard.sh. This also drops a second ~55s sweep off
# every alert that fires.
TOP=$(grep -m1 '^\[' alert-body.txt | sed 's/^\[\([0-9]*\)\] /[\1] /')

{
  echo "===================================================================="
  echo "FIRED at $(date '+%F %T %Z')"
  echo "$OUT"
} >> "$LOG"

/usr/bin/osascript -e "display notification \"$TOP\" with title \"Sharp Alert · $COUNT new\" sound name \"Glass\"" 2>/dev/null

send_mail "Sharp Alert — $COUNT new high-conviction play(s)" alert-body.txt "$EMAIL_TO" "$EMAIL_BCC"

echo "[$(date '+%F %T %Z')] emailed $COUNT play(s) to $EMAIL_TO (bcc: $EMAIL_BCC)" >> "$LOG"

# Discord is NOT sent from here any more. run-picks.sh is now the single
# publisher for BOTH X and Discord — one selection pass, one moment, two
# renderings — so the two feeds can no longer drift apart. This path is email
# only. (Sending from here as well would double-post every play.)
# Same plays to X and Discord as ALERTS (not graded picks) — alertpost.py
# skips anything picks.py is about to publish with a price, so nothing goes
# out twice. Added 2026-09-22 after a 94-score first-inning play reached the
# email and nowhere else.
# 2026-09-26 (Santhosh: "moving forward, let's only send the graded,
# unit-sized plays"): the NOT GRADED alert posts to X and Discord are OFF.
# run-picks.sh is the only public publisher now; this path is email only.
# Re-enable by uncommenting the line below.
# /usr/bin/python3 alertpost.py "$PLAYS" >> "$LOG" 2>&1
echo "[$(date '+%F %T %Z')] X/Discord alert posts disabled 2026-09-26 (picks only)" >> "$LOG"
rm -f "$PLAYS"

exit 0
