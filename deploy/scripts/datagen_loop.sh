#!/bin/bash
set -u
BASE=${BASE_DIR:-/app}
TEAM=${TEAM_DIR:-$BASE/nimbus-team}
NB=$BASE/Nimbus
OUT="$TEAM/data/nnue_train.txt"
PAUSE="$TEAM/PAUSE_DATAGEN"
LOG="$TEAM/logs/datagen.log"
SF="${STOCKFISH_BIN:-/usr/games/stockfish}"
[ -x "$SF" ] || SF=$(command -v stockfish || true)
mkdir -p "$TEAM/data" "$TEAM/logs"
cd "$NB" || exit 1

while true; do
  if [ -e "$PAUSE" ]; then sleep 5; continue; fi

  # rotate/compress data when over the limit
  MAX_MB="${DATAGEN_MAX_MB:-2048}"
  if [ -f "$OUT" ]; then
    SZ=$(stat -c%s "$OUT" 2>/dev/null || echo 0)
    if [ "$SZ" -gt $((MAX_MB * 1024 * 1024)) ]; then
      TS=$(date -u +%Y%m%d-%H%M%S)
      nice -n 15 gzip -1 -c "$OUT" > "$TEAM/data/archive_$TS.txt.gz" && : > "$OUT"
      echo "$(date -u +%FT%TZ) rotated data ($SZ bytes) -> archive_$TS.txt.gz" >> "$LOG"
      find "$TEAM/data" -name 'archive_*.txt.gz' -mtime +14 -delete 2>/dev/null || true
    fi
  fi

  CHAMP="$TEAM/champion/nimbus.exe"
  [ -x "$CHAMP" ] || CHAMP="$NB/build/nimbus.exe"
  NNUE_ARG=""
  if [ -f "$TEAM/nets/champion.nnue" ] && [ "${DATAGEN_USE_NNUE:-1}" = "1" ]; then
    NNUE_ARG="--nnue-file $TEAM/nets/champion.nnue"
  fi

  TMP=$(mktemp "$TEAM/data/.chunk_XXXXXX.txt") || { sleep 5; continue; }
  nice -n 10 python3 tools/gen_nnue_data.py \
    --games "${DATAGEN_GAMES:-40}" --movetime "${DATAGEN_MOVETIME:-30}" --max-plies 100 \
    --random-plies 4 --opening-attempts 8 --opening-depth 6 --opening-max-cp 120 \
    --adjudicate-cp 1500 --adjudicate-plies 8 \
    --label-depth "${DATAGEN_LABEL_DEPTH:-6}" --label-workers "${DATAGEN_LABEL_WORKERS:-1}" \
    --max-seen 300000 \
    --stockfish "$SF" \
    --nimbus "$CHAMP" $NNUE_ARG \
    --pause-flag "$PAUSE" \
    --output "$TMP" \
    --seed $(( (RANDOM<<15) ^ $$ ^ $(date +%s) )) \
    >> "$LOG" 2>&1
  rc=$?
  if [ $rc -eq 0 ] && [ -s "$TMP" ]; then cat "$TMP" >> "$OUT"; fi
  rm -f "$TMP"
  LINES=$(wc -l < "$OUT" 2>/dev/null || echo 0)
  echo "$(date -u +%FT%TZ) datagen chunk rc=$rc games=${DATAGEN_GAMES:-40} lines_total=$LINES" >> "$LOG"
  sleep 2
done
