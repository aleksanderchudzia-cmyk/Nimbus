#!/bin/bash
# Auto NNUE training loop: train when data >= next threshold, then benchmark
# NNUE vs classical eval (SPRT) and promote only on "H1 accepted (A stronger)".
set -u
BASE=${BASE_DIR:-/app}
TEAM=${TEAM_DIR:-$BASE/nimbus-team}
NB=$BASE/Nimbus
LOG="$TEAM/logs/train.log"
BLOG="$TEAM/logs/nnue_bench.log"
DATA="$TEAM/data/nnue_train.txt"
NETS="$TEAM/nets"
NEXT_FILE="$TEAM/nnue_next_lines"
mkdir -p "$NETS" "$TEAM/logs" "$TEAM/experiments"
cd "$NB" || exit 1

if [ ! -f "$NEXT_FILE" ]; then echo "${NNUE_TRAIN_AT_LINES:-4000000}" > "$NEXT_FILE"; fi

while true; do
  if [ -e "$TEAM/PAUSE_DATAGEN" ]; then sleep 10; continue; fi
  LINES=$(wc -l < "$DATA" 2>/dev/null || echo 0)
  NEXT=$(cat "$NEXT_FILE" 2>/dev/null || echo 4000000)
  if [ "$LINES" -lt "$NEXT" ] 2>/dev/null; then
    sleep 60; continue
  fi

  echo "=== $(date -u +%FT%TZ) training start: $LINES positions ===" >> "$LOG"
  RESUME=""
  [ -f "$NETS/cand.nnue.float.npz" ] && RESUME="--resume $NETS/cand.nnue.float.npz"
  nice -n 15 python3 -u tools/train_nnue.py \
      --features "${NNUE_FEATURES:-halfkp}" \
      --h2 "${NNUE_H2:-64}" --buckets "${NNUE_BUCKETS:-1}" \
      --data "$DATA" --out "$NETS/cand.nnue" \
      --epochs "${NNUE_EPOCHS:-16}" --batch "${NNUE_BATCH:-256}" --val-frac 0.05 \
      --max-positions "${NNUE_MAX_POSITIONS:-0}" \
      $RESUME >> "$LOG" 2>&1
  trc=$?
  if [ $trc -ne 0 ] || [ ! -s "$NETS/cand.nnue" ]; then
    echo "$(date -u +%FT%TZ) training failed rc=$trc; backoff 10min" >> "$LOG"
    sleep 600; continue
  fi
  echo "$(date -u +%FT%TZ) training done ($(wc -c < "$NETS/cand.nnue") bytes); benchmark NNUE vs PeSTO" >> "$LOG"

  TS=$(date -u +%Y%m%d-%H%M%S)
  EXP="$TEAM/experiments/nnue_$TS"
  mkdir -p "$EXP"
  CHAMP="$TEAM/champion/nimbus.exe"
  : > "$BLOG"
  nice -n 10 python3 -u tools/fishtest.py --mode self \
      --nimbus "$CHAMP" --nimbus-b "$CHAMP" \
      --a-name "NNUE-cand" --b-name "PeSTO" \
      --nimbus-option UseNNUE=true --nimbus-option "EvalFile=$NETS/cand.nnue" \
      --b-option UseNNUE=false \
      --paired --games "${NNUE_BENCH_GAMES:-100}" --movetime "${NNUE_BENCH_MOVETIME:-100}" \
      --max-plies 200 \
      --sprt "${NNUE_BENCH_SPRT:-10}" --sprt-elo0 0 \
      --book "$NB/books/nimbus_book.txt" --no-analysis \
      --outdir "$EXP" --log-file "$BLOG" >> "$LOG" 2>&1
  brc=$?
  if grep -q "H1 accepted (A stronger)" "$BLOG" 2>/dev/null; then
    cp "$NETS/cand.nnue" "$NETS/champion.nnue"
    [ -f "$NETS/cand.nnue.float.npz" ] && cp "$NETS/cand.nnue.float.npz" "$NETS/champion.nnue.float.npz"
    echo "$(date -u +%FT%TZ) NNUE PROMOTED -> nets/champion.nnue" >> "$LOG"
    "$BASE/scripts/export_nnue.sh" >> "$LOG" 2>&1 || true
    pkill -TERM -f "lichess-bot.py --config" 2>/dev/null || true
  else
    echo "$(date -u +%FT%TZ) NNUE not promoted (brc=$brc); champion unchanged" >> "$LOG"
  fi
  echo $(( LINES + ${NNUE_TRAIN_STEP:-2000000} )) > "$NEXT_FILE"
  sleep 30
done
