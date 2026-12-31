#!/bin/bash
set -u
BASE=${BASE_DIR:-/app}
TEAM=${TEAM_DIR:-$BASE/nimbus-team}
LB=$BASE/lichess-bot
TOK="$TEAM/secrets/lichess_token.txt"
while true; do
  if [ ! -s "$TOK" ]; then
    echo "$(date -u +%FT%TZ) no token yet, waiting" >> "$TEAM/logs/bot_supervisor.log"
    sleep 30
    continue
  fi
  python3 "$BASE/scripts/make_config.py" >> "$TEAM/logs/bot_supervisor.log" 2>&1
  cd "$LB" || exit 1
  python3 lichess-bot.py --config "$TEAM/lichess-bot.runtime.yml" -l "$TEAM/logs/bot.log"
  rc=$?
  echo "$(date -u +%FT%TZ) lichess-bot exited rc=$rc; restarting in 5s" >> "$TEAM/logs/bot_supervisor.log"
  sleep 5
done
