#!/bin/bash
# Chain: wait for datagen v2 -> train v6 -> verify net load -> NNUE A/B (400 games @100ms).
set -u
cd "$(dirname "$0")/.." || exit 1
LOG=data/v6_pipeline.log
exec >"$LOG" 2>&1
echo "[pipeline] start $(date '+%F %T')"

# 1) Wait for datagen to finish (it prints a final "done: ..." line).
while ! grep -q '^done:' data/gen_v2.log 2>/dev/null; do
    sleep 30
done
echo "[pipeline] datagen: $(grep '^done:' data/gen_v2.log | tail -n 1)"
sz=$(wc -c < data/nnue_self_v2.txt 2>/dev/null || echo 0)
echo "[pipeline] v2 bytes: $sz"
if [ "$sz" -lt 2000000 ]; then
    echo "[pipeline] ABORT: v2 data file too small"
    exit 1
fi

# 2) Train v6 on v1_h + v2.
echo "[pipeline] training start $(date '+%F %T')"
python -u tools/train_nnue.py --features kp768 \
    --data "data/nnue_self_v1_h.txt,data/nnue_self_v2.txt" \
    --lambda-result 0.7 --epochs 20 --max-positions 3000000 \
    --out nets/nimbus_v6.nnue
rc=$?
if [ $rc -ne 0 ] || [ ! -s nets/nimbus_v6.nnue ]; then
    echo "[pipeline] ABORT: training failed rc=$rc"
    exit 1
fi
echo "[pipeline] trained OK $(date '+%F %T'), net bytes: $(wc -c < nets/nimbus_v6.nnue)"

# 3) Verify the net loads in the deployed engine build.
out=$(printf 'uci\nsetoption name UseNNUE value true\nsetoption name EvalFile value nets/nimbus_v6.nnue\nsetoption name EvalParams value params/eval_candidate.txt\nposition startpos\ngo depth 6\nquit\n' | build/nimbus_33_dtz.exe 2>&1)
if echo "$out" | grep -q "NNUE not loaded"; then
    echo "[pipeline] ABORT: net failed to load"
    echo "$out"
    exit 1
fi
if ! echo "$out" | grep -q "bestmove"; then
    echo "[pipeline] ABORT: probe produced no bestmove"
    echo "$out"
    exit 1
fi
echo "[pipeline] net loads OK"

# 4) A/B: PeSTO (A) vs NNUE v6 (B), same binary, 400 paired games @ 100ms.
mkdir -p fishtest_nnue_v6_ab
echo "[pipeline] A/B start $(date '+%F %T')"
python -u tools/fishtest.py --mode self --paired --no-analysis --movetime 100 \
    --games 400 --seed 6161 \
    --nimbus build/nimbus_33_dtz.exe --nimbus-b build/nimbus_33_dtz.exe \
    --nimbus-option UseNNUE=false \
    --b-option UseNNUE=true --b-option EvalFile=nets/nimbus_v6.nnue \
    --nimbus-option EvalParams=params/eval_candidate.txt \
    --b-option EvalParams=params/eval_candidate.txt \
    --a-name "Nimbus 3.3 PeSTO" --b-name "Nimbus 3.3 NNUE v6" \
    --outdir fishtest_nnue_v6_ab --log-file fishtest_nnue_v6_ab/match.log
rc=$?
echo "[pipeline] A/B finished rc=$rc $(date '+%F %T')"
tail -n 20 fishtest_nnue_v6_ab/match.log
