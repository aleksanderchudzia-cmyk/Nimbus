#!/bin/bash
set -u
BASE=${BASE_DIR:-/app}
TEAM=${TEAM_DIR:-$BASE/nimbus-team}
NB=$BASE/Nimbus
LOG="$TEAM/logs/update.log"
INTERVAL="${GIT_PULL_INTERVAL:-600}"
mkdir -p "$TEAM/logs"
cd "$NB" || exit 1

while true; do
  sleep "$INTERVAL"
  if [ "$INTERVAL" -le 0 ] 2>/dev/null; then sleep 60; continue; fi
  git fetch -q origin main 2>>"$LOG" || { echo "$(date -u +%FT%TZ) fetch failed" >> "$LOG"; continue; }
  LOCAL=$(git rev-parse HEAD)
  REMOTE=$(git rev-parse origin/main)
  if [ "$LOCAL" = "$REMOTE" ]; then continue; fi
  echo "$(date -u +%FT%TZ) new commit $LOCAL -> $REMOTE" >> "$LOG"
  CHANGED=$(git diff --name-only "$LOCAL" "$REMOTE" 2>/dev/null || echo "")
  if ! echo "$CHANGED" | grep -qE '^(src/|books/|params/|build\.sh|Makefile|tools/|tests/)'; then
    git pull -q --ff-only origin main >>"$LOG" 2>&1 || true
    echo "$(date -u +%FT%TZ) docs-only change; pulled without rebuild" >> "$LOG"
    continue
  fi
  if ! git pull -q --ff-only origin main >>"$LOG" 2>&1; then
    echo "$(date -u +%FT%TZ) pull failed (dirty tree?)" >> "$LOG"
    git reset -q --hard "$LOCAL" || true
    continue
  fi
  if sh build.sh >>"$LOG" 2>&1 && "$BASE/scripts/smoke_test.sh" "$NB/build/nimbus.exe"; then
    cp "$NB/build/nimbus.exe" "$TEAM/champion/nimbus.exe.new" && mv "$TEAM/champion/nimbus.exe.new" "$TEAM/champion/nimbus.exe"
    echo "$(date -u +%FT%TZ) build+smoke OK; promoted engine $REMOTE; restarting bot" >> "$LOG"
    if [ "${AUTO_DEPLOY:-1}" = "1" ]; then pkill -TERM -f "lichess-bot.py --config" 2>/dev/null || true; fi
  else
    echo "$(date -u +%FT%TZ) build or smoke test FAILED; rollback code to $LOCAL, champion unchanged" >> "$LOG"
    git reset -q --hard "$LOCAL" || true
    sh build.sh >>"$LOG" 2>&1 || true
  fi
done
