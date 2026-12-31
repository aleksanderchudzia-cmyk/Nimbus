#!/bin/bash
set -u
BASE=${BASE_DIR:-/app}
TEAM=$BASE/nimbus-team
NB=$BASE/Nimbus
export BASE_DIR="$BASE"
export TEAM_DIR="$TEAM"

mkdir -p "$TEAM"/{champion,challenger,data,experiments,logs,secrets,nets,lock} "$BASE/bot-games"
chmod 700 "$TEAM/secrets" 2>/dev/null || true

if [ -n "${LICHESS_TOKEN:-}" ]; then
  printf '%s' "$LICHESS_TOKEN" > "$TEAM/secrets/lichess_token.txt"
  chmod 600 "$TEAM/secrets/lichess_token.txt"
fi

if [ ! -x "$TEAM/champion/nimbus.exe" ]; then
  cp "$NB/build/nimbus.exe" "$TEAM/champion/nimbus.exe"
  chmod +x "$TEAM/champion/nimbus.exe"
  echo "$(date -u +%FT%TZ) seeded champion from build" >> "$TEAM/logs/entrypoint.log"
fi

python3 "$BASE/scripts/make_config.py" || true

run_role() {
  case "$1" in
    game_watch) exec "$BASE/scripts/game_watch.sh" ;;
    datagen)    exec "$BASE/scripts/datagen_loop.sh" ;;
    train)      exec "$BASE/scripts/train_loop.sh" ;;
    update)     exec "$BASE/scripts/update_loop.sh" ;;
    bot)        exec "$BASE/scripts/bot_supervisor.sh" ;;
  esac
}

declare -A PIDS
start() { run_role "$1" & PIDS[$1]=$!; }

for r in game_watch datagen train update bot; do start "$r"; done

cleanup() {
  echo "$(date -u +%FT%TZ) shutting down" >> "$TEAM/logs/entrypoint.log"
  for p in "${PIDS[@]}"; do kill "$p" 2>/dev/null || true; done
  pkill -TERM -f lichess-bot.py 2>/dev/null || true
  wait 2>/dev/null || true
  exit 0
}
trap cleanup TERM INT

while true; do
  sleep 10
  for r in "${!PIDS[@]}"; do
    if ! kill -0 "${PIDS[$r]}" 2>/dev/null; then
      echo "$(date -u +%FT%TZ) child $r died, restarting" >> "$TEAM/logs/entrypoint.log"
      start "$r"
    fi
  done
done
