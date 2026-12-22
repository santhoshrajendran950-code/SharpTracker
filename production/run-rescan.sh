#!/bin/bash
# Weekly sharp rescan (rescan.py). launchd fires this Monday 06:00 and again
# every 3 hours through Monday night, plus Tuesday 06:00 as a catch-up: a Mac
# that slept through 06:00 runs it on wake, one that was off runs it at the
# next slot. Only the first good run of the week does anything; later slots exit.
#
# Email on any failure: non-zero exit, a hang past 60 min, or a crash.
# A run that never starts (Mac off all Monday) can't email from here; the
# heartbeat below is checked from the cloud for that (docs/rescan.md).
#
# RESCAN_MODE=review (default): writes sharps-proposed.json and emails the
#   adds/drops; sharps.json (the live list) is untouched until approved with
#   `python3 rescan.py --approve`.
# RESCAN_MODE=auto: also writes sharps.json, and emails the changes.
cd "$(dirname "$0")" || exit 1
LOG=rescan.log
EMAIL_TO="SharpTracker5000@gmail.com"
MODE="${RESCAN_MODE:-review}"
. "$(dirname "$0")/sendmail.sh"

# Already done this week (since Monday 00:00 local)?
MON=$(python3 -c 'import datetime as d; t=d.date.today(); print((t-d.timedelta(days=t.weekday())).isoformat())')
if [ -f rescan-status.json ] && python3 -c "import json,sys; s=json.load(open('rescan-status.json')); sys.exit(0 if s.get('ok') and s['run'][:10] >= '$MON' else 1)" 2>/dev/null; then
  exit 0
fi

echo "=== $(date '+%F %T %Z') mode=$MODE" >> "$LOG"
ARGS=""; [ "$MODE" = auto ] && ARGS="--apply"
/usr/bin/perl -e 'alarm 3600; exec @ARGV' /usr/bin/python3 rescan.py $ARGS > rescan-out.txt 2>&1
CODE=$?
cat rescan-out.txt >> "$LOG"

heartbeat() {   # $1 ok|fail — tiny status file on the repo's heartbeat branch, read by the cloud check
  local body sha
  body=$(printf '{"ok": %s, "at": "%s", "exit": %s}\n' "$1" "$(date -u +%FT%TZ)" "$CODE" | base64)
  sha=$(gh api "repos/santhoshrajendran950-code/SharpTracker/contents/rescan-heartbeat.json?ref=heartbeat" --jq .sha 2>/dev/null)
  gh api -X PUT "repos/santhoshrajendran950-code/SharpTracker/contents/rescan-heartbeat.json" \
    -f message="rescan heartbeat" -f branch=heartbeat -f content="$body" ${sha:+-f sha="$sha"} >/dev/null 2>>"$LOG" \
    || echo "[$(date '+%F %T %Z')] heartbeat push failed" >> "$LOG"
}

if [ $CODE -ne 0 ]; then
  WHY="exit $CODE"; [ $CODE -eq 142 ] && WHY="timed out after 60 min"
  echo "[$(date '+%F %T %Z')] rescan FAILED ($WHY)" >> "$LOG"
  { echo "The weekly sharp rescan FAILED ($WHY) at $(date '+%a %b %-d %-I:%M %p %Z')."
    echo "The live list was not changed. It retries every 3 hours today and Tuesday 6 AM."
    echo; echo "Last output:"; tail -25 rescan-out.txt; } > rescan-fail-body.txt
  send_mail "Weekly sharp rescan — FAILED" rescan-fail-body.txt "$EMAIL_TO"
  heartbeat false
  exit 0
fi
send_mail "Weekly sharp rescan — $( [ "$MODE" = auto ] && echo "list updated" || echo "changes to review")" rescan-body.txt "$EMAIL_TO"
heartbeat true
exit 0
