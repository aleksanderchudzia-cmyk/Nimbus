#!/bin/bash
set -u
BASE=${BASE_DIR:-/app}
TEAM=${TEAM_DIR:-$BASE/nimbus-team}
TOK="$TEAM/secrets/lichess_token.txt"
PAUSE="$TEAM/PAUSE_DATAGEN"
INTERVAL="${GAME_WATCH_INTERVAL:-20}"
while true; do
  sleep "$INTERVAL"
  if [ ! -s "$TOK" ]; then continue; fi
  TOKEN=$(tr -d '\r\n' < "$TOK")
  PLAYING=$(curl -s --max-time 10 -H "Authorization: Bearer $TOKEN" \
      https://lichess.org/api/account/playing 2>/dev/null | \
      python3 -c 'import sys,json
try:
    d=json.load(sys.stdin)
    print(len(d.get("nowPlaying",[])))
except Exception:
    print(-1)' 2>/dev/null || echo -1)
  if [ "$PLAYING" -gt 0 ] 2>/dev/null; then
    touch "$PAUSE"
  else
    rm -f "$PAUSE"
  fi
done
