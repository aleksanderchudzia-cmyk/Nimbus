#!/bin/bash
set -u
BASE=${BASE_DIR:-/app}
TEAM=${TEAM_DIR:-$BASE/nimbus-team}
NB=$BASE/Nimbus
LOG="$TEAM/logs/train.log"
BLOG="$TEAM/logs/nnue_bench.log"
DATA="$TEAM/data/nnue_train.txt"
NETS="$TEAM/nets"
NEXT_FILE="$TEAM/nnue_next_lines"
SF="${STOCKFISH_BIN:-/usr/games/stockfish}"
[ -x "$SF" ] || SF=$(command -v stockfish || true)
mkdir -p "$NETS" "$TEAM/logs" "$TEAM/experiments"
cd "$NB" || exit 1

if [ ! -f "$NEXT_FILE" ]; then echo "${NNUE_TRAIN_AT_LINES:-200000}" > "$NEXT_FILE"; fi

while true; do
  if [ -e "$TEAM/PAUSE_DATAGEN" ]; then sleep 10; continue; fi
  LINES=$(wc -l < "$DATA" 2>/dev/null || echo 0)
  NEXT=$(cat "$NEXT_FILE" 2>/dev/null || echo 200000)
  if [ "$LINES" -lt "$NEXT" ] 2>/dev/null; then
    sleep 60; continue
  fi

  echo "=== $(date -u +%FT%TZ) training start: $LINES positions (resume if available) ===" >> "$LOG"
  RESUME=""
  [ -f "$NETS/cand.nnue.float.npz" ] && RESUME="--resume $NETS/cand.nnue.float.npz"
  nice -n 15 python3 tools/train_nnue.py \
      --features kp768 --h2 "${NNUE_H2:-64}" --buckets "${NNUE_BUCKETS:-4}" \
      --data "$DATA" --out "$NETS/cand.nnue" \
      --epochs "${NNUE_EPOCHS:-2}" --batch "${NNUE_BATCH:-256}" --val-frac 0.05 \
      $RESUME >> "$LOG" 2>&1
  trc=$?
  if [ $trc -ne 0 ] || [ ! -f "$NETS/cand.nnue" ]; then
    echo "$(date -u +%FT%TZ) training failed rc=$trc; backoff 10min" >> "$LOG"
    sleep 600; continue
  fi
  echo "$(date -u +%FT%TZ) training done; benchmarking cand.nnue vs classical champion" >> "$LOG"

  TS=$(date -u +%Y%m%d-%H%M%S)
  EXP="$TEAM/experiments/nnue_$TS"
  mkdir -p "$EXP"
  CHAMP="$TEAM/champion/nimbus.exe"
  nice -n 10 python3 tools/fishtest.py --mode self \
      --nimbus "$CHAMP" --nimbus-b "$CHAMP" \
      --nimbus-option UseNNUE=true --nimbus-option "EvalFile=$NETS/cand.nnue" \
      --b-option UseNNUE=false \
      --paired --games "${NNUE_BENCH_GAMES:-40}" --movetime "${NNUE_BENCH_MOVETIME:-100}" \
      --sprt "${NNUE_BENCH_SPRT:-12}" --sprt-elo0 0 \
      --book "$NB/books/nimbus_book.txt" --no-analysis \
      --outdir "$EXP" --log-file "$BLOG" >> "$LOG" 2>&1
  brc=$?
  if grep -q "H1 accepted (A stronger)" "$BLOG" 2>/dev/null; then
    cp "$NETS/cand.nnue" "$NETS/champion.nnue"
    [ -f "$NETS/cand.nnue.float.npz" ] && cp "$NETS/cand.nnue.float.npz" "$NETS/champion.nnue.float.npz"
    echo "$(date -u +%FT%TZ) NNUE PROMOTED (sprt brc=$brc) -> champion.nnue" >> "$LOG"
    pkill -TERM -f "lichess-bot.py --config" 2>/dev/null || true
  else
    echo "$(date -u +%FT%TZ) NNUE not promoted (brc=$brc); champion unchanged" >> "$LOG"
  fi
  echo $(( LINES + ${NNUE_TRAIN_STEP:-100000} )) > "$NEXT_FILE"
  sleep 30
done
