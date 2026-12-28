#!/bin/bash
# Followed-wallet bet emails (followwatch.py). launchd runs this every 60 s
# (com.nightlyline.followwatch) on the Mac; on a Linux server use cron
# (* * * * * /path/run-followwatch.sh) or a systemd timer. Portable bash + python3. It does not run while the Mac sleeps; the first
# run after wake bundles anything missed into one "placed while the watcher was
# off" email.
#
# To: Santhosh only. Never add the subscriber BCC list here.
# If the data-api read fails 15 runs in a row (~15 min), one failure email goes
# out; the next good run resets it.
cd "$(dirname "$0")" || exit 1
LOG=followwatch.log
EMAIL_TO="${FOLLOW_EMAIL_TO:?set FOLLOW_EMAIL_TO (Santhosh only)}"
. "$(dirname "$0")/sendmail.sh"

OUT=$(perl -e 'alarm 120; exec @ARGV' "${PYTHON:-python3}" followwatch.py 2>>"$LOG")
CODE=$?
if [ $CODE -ne 0 ]; then
  N=$(( $(cat followwatch-fails 2>/dev/null || echo 0) + 1 )); echo $N > followwatch-fails
  echo "[$(date '+%F %T %Z')] run failed (exit $CODE, $N in a row)" >> "$LOG"
  if [ $N -eq 15 ]; then
    { echo "The getsonbase bet watcher has failed 15 runs in a row (since about $(python3 -c 'import datetime as d; print((d.datetime.now()-d.timedelta(minutes=15)).strftime("%-I:%M %p"))'))."
      echo "Bets placed meanwhile will be emailed once it recovers."; echo; tail -15 "$LOG"; } > followwatch-fail-body.txt
    send_mail "Bet watcher FAILING" followwatch-fail-body.txt "$EMAIL_TO"
  fi
  exit 0
fi
rm -f followwatch-fails
[ -z "$OUT" ] && exit 0
while IFS=$'\t' read -r tag subj body; do
  [ "$tag" = MAIL ] || continue
  echo "[$(date '+%F %T %Z')] send: $subj" >> "$LOG"
  send_mail "$subj" "$body" "$EMAIL_TO"
done <<< "$OUT"
exit 0
