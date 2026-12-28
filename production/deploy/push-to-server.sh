#!/bin/bash
# Run ON THE MAC. Copies SharpTracker to the server, from the LIVE copy
# (~/.nightly-line), never from this repo: the repo has the email addresses and
# folder ids replaced with placeholders, and some files have drifted.
#
#   deploy/push-to-server.sh SERVER_IP           first copy: code + state + ~/nl-research
#   deploy/push-to-server.sh SERVER_IP --code    later updates: *.py and *.sh only
#   deploy/push-to-server.sh SERVER_IP --state   cutover: final state files only
#
# After every copy it lays this repo's production/deploy/ folder over the
# server's and applies deploy/server-patches/*.patch (the server-only fixes:
# mail and the weekly sheet without the claude CLI, Novig keys from the env file).
# Once the server is live (/opt/nightly-line/.LIVE exists) the first-copy mode
# refuses to run: it would overwrite the server's ledgers with the Mac's.
set -euo pipefail
IP=${1:?usage: push-to-server.sh SERVER_IP [--code|--state]}
MODE=${2:-full}
S=root@$IP
KEY=${SSH_KEY:-$HOME/.ssh/sharptracker}
SSH="ssh -i $KEY -o StrictHostKeyChecking=accept-new"
SRC=$HOME/.nightly-line
DEPLOY=$(cd "$(dirname "$0")" && pwd)
APP=/opt/nightly-line

$SSH "$S" "mkdir -p $APP /opt/nl-research"

case "$MODE" in
  full)
    if $SSH "$S" "test -e $APP/.LIVE"; then
      echo "!! the server is live: a full copy would overwrite its ledgers. Use --code or --state." >&2
      exit 1
    fi
    rsync -a -e "$SSH" --exclude '*.log' --exclude '*.err' --exclude '__pycache__' \
      --exclude '*.bak-*' --exclude '_backups/' "$SRC/" "$S:$APP/"
    rsync -a -e "$SSH" "$HOME/nl-research/" "$S:/opt/nl-research/"
    ;;
  --code)
    rsync -a -e "$SSH" --include '*/' --include '*.py' --include '*.sh' --include '*.json.example' \
      --exclude '__pycache__/' --exclude '_backups/' --exclude '*' --prune-empty-dirs "$SRC/" "$S:$APP/"
    ;;
  --state)
    cd "$SRC"
    rsync -a -e "$SSH" picks.jsonl signals.jsonl alerts-posted.jsonl check-snapshot.json \
      check-alert-snapshot.json followwatch-state.json bets.jsonl wallethist.json "$S:$APP/"
    ;;
  *) echo "unknown mode $MODE" >&2; exit 2 ;;
esac

# this repo's deploy/ folder is newer than the Mac's copy of it (the env file stays)
rsync -a -e "$SSH" --exclude 'nightly-line.env' "$DEPLOY/" "$S:$APP/deploy/"

$SSH "$S" "command -v patch >/dev/null || (apt-get update -qq && apt-get install -y -qq patch)"
# server-only patches; skip any that are already in place
for p in "$DEPLOY"/server-patches/*.patch; do
  name=$(basename "$p")
  if $SSH "$S" "cd $APP && patch -p2 -R --dry-run --batch -s" < "$p" >/dev/null 2>&1; then
    echo "  $name: already applied"
  else
    $SSH "$S" "cd $APP && patch -p2 --forward --batch -s" < "$p" && echo "  $name: applied"
  fi
done

$SSH "$S" "id -u nightly >/dev/null 2>&1 && chown -R nightly:nightly $APP /opt/nl-research || true"
echo "copied ($MODE) to $IP"
