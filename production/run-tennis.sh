#!/bin/bash
# Tennis big-play watcher (tennis_watch.py): every 10 min, around the clock,
# pregame AND in-play. Any output = new big play -> email + Mac notification.
# Santhosh 2026-11-06: "Alert me whenever a big tennis play like Ruud comes in.
# Always email." To Santhosh only, no BCC.
cd "$(dirname "$0")" || exit 1
EMAIL_TO="YOUR_EMAIL@example.com"
. "$(dirname "$0")/sendmail.sh"
LOG=tennis.log
FAIL_STAMP=".tennis-fail-emailed"

OUT=$(/usr/bin/python3 tennis_watch.py 2>tennis.err)
CODE=$?
if [ $CODE -ne 0 ]; then
  echo "[$(date '+%F %T %Z')] tennis watch failed (exit $CODE): $(tail -1 tennis.err)" >> "$LOG"
  LAST=$(cat "$FAIL_STAMP" 2>/dev/null || echo 0)
  if [ $(( $(date +%s) - LAST )) -ge 10800 ]; then   # at most one failure email per 3h
    { echo "The tennis big-play watcher FAILED at $(date '+%F %T %Z') (exit $CODE)."
      echo "Until this clears, no email does NOT mean no big tennis play."; echo; cat tennis.err; } > tennis-fail-body.txt
    send_mail "Tennis watch — scan FAILED" tennis-fail-body.txt "$EMAIL_TO"
    date +%s > "$FAIL_STAMP"
  fi
  exit 0
fi
rm -f "$FAIL_STAMP"
if [ -z "$OUT" ]; then
  echo "[$(date '+%F %T %Z')] nothing new" >> "$LOG"
  exit 0
fi

printf '%s\n' "$OUT" > tennis-body.txt
{ echo "=== FIRED $(date '+%F %T %Z') ==="; echo "$OUT"; } >> "$LOG"
TOP=$(grep -m1 -E '^(NEW|UPSIZED) ' tennis-body.txt | sed -E 's/^(NEW|UPSIZED) +//' | cut -c1-60)
/usr/bin/osascript -e "display notification \"$TOP\" with title \"Big tennis play\" sound name \"Glass\"" 2>/dev/null
send_mail "Big tennis play — $TOP" tennis-body.txt "$EMAIL_TO"
echo "[$(date '+%F %T %Z')] emailed $EMAIL_TO" >> "$LOG"
exit 0
