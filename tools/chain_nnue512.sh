#!/bin/bash
# NNUE #1: H1=512 net. Train v7 -> probes -> A/B vs PeSTO -> TM match (60+1) at night.
set -u
cd "$(dirname "$0")/.." || exit 1
LOG=data/nnue512_pipeline.log
exec >"$LOG" 2>&1
PY="C:/Users/Komputer/AppData/Local/Python/pythoncore-3.15-64/python.exe"
echo "[nn512] start $(date '+%F %T')"

# 1) Train 512-wide net on the existing corpus.
echo "[nn512] training start $(date '+%F %T')"
OMP_NUM_THREADS=8 OPENBLAS_NUM_THREADS=8 "$PY" -u tools/train_nnue.py --features kp768 \
    --data "data/nnue_self_v1_h.txt,data/nnue_self_v2.txt" \
    --lambda-result 0.7 --epochs 16 --max-positions 3000000 \
    --out nets/nimbus_v7_512.nnue
rc=$?
if [ $rc -ne 0 ] || [ ! -s nets/nimbus_v7_512.nnue ]; then
    echo "[nn512] ABORT: training failed rc=$rc"
    exit 1
fi
echo "[nn512] trained OK $(date '+%F %T'), net bytes: $(wc -c < nets/nimbus_v7_512.nnue)"

# 2) Net loads and material sanity (book off so startpos returns a score).
out=$(printf 'uci\nsetoption name OwnBook value false\nsetoption name UseNNUE value true\nsetoption name EvalFile value nets/nimbus_v7_512.nnue\nsetoption name EvalParams value params/eval_candidate.txt\nisready\nposition startpos\ngo depth 1\nposition fen 4k3/8/8/8/8/8/8/3QK3 w - - 0 1\ngo depth 1\nposition fen 3qk3/8/8/8/8/8/8/4K3 b - - 0 1\ngo depth 1\nquit\n' | build/nimbus_nnue512.exe 2>&1)
if echo "$out" | grep -q "NNUE not loaded"; then
    echo "[nn512] ABORT: net failed to load"
    echo "$out" | head -20
    exit 1
fi
scores=$(echo "$out" | grep -o "score cp -\?[0-9]*" | awk '{print $3}' | tr '\n' ' ')
echo "[nn512] depth-1 scores (startpos, KQ-white, KQ-black): $scores"
ok=$(echo "$scores" | awk '{s=($1<0?-$1:$1); a=$2; b=$3; d=a-b; if(d<0)d=-d; if(s<=50 && a>=800 && b>=800 && d<=60) print 1; else print 0}')
if [ "$ok" != "1" ]; then
    echo "[nn512] ABORT: material/scale sanity failed"
    exit 1
fi
echo "[nn512] net sanity OK"

# 3) A/B vs PeSTO: same binary, 400 paired games @ 100ms.
mkdir -p fishtest_nnue_v7_ab
echo "[nn512] A/B start $(date '+%F %T')"
"$PY" -u tools/fishtest.py --mode self --paired --no-analysis --movetime 100 \
    --games 400 --seed 6262 \
    --nimbus build/nimbus_nnue512.exe --nimbus-b build/nimbus_nnue512.exe \
    --nimbus-option UseNNUE=false \
    --b-option UseNNUE=true --b-option EvalFile=nets/nimbus_v7_512.nnue \
    --nimbus-option EvalParams=params/eval_candidate.txt \
    --b-option EvalParams=params/eval_candidate.txt \
    --a-name "PeSTO-512bin" --b-name "NNUE512-v7" \
    --outdir fishtest_nnue_v7_ab --log-file fishtest_nnue_v7_ab/match.log
rc=$?
echo "[nn512] A/B finished rc=$rc $(date '+%F %T')"

# 4) TM match at night: 3.3 vs 3.5 TM, TC 60+1, up to 120 games.
mkdir -p fishtest_tm35_ab3
echo "[nn512] TM match start $(date '+%F %T')"
"$PY" -u tools/fishtest.py --mode self --paired --no-analysis --tc "60+1" \
    --games 120 --seed 7878 --sprt 20 --sprt-elo0 0 \
    --nimbus build/nimbus_33_dtz.exe --nimbus-b build/nimbus_35_tm.exe \
    --nimbus-option EvalParams=params/eval_candidate.txt \
    --b-option EvalParams=params/eval_candidate.txt \
    --a-name "Nimbus-3.3" --b-name "Nimbus-3.5-TM" \
    --outdir fishtest_tm35_ab3 --log-file fishtest_tm35_ab3/match.log
rc=$?
echo "[nn512] TM match finished rc=$rc $(date '+%F %T')"
tail -n 4 fishtest_tm35_ab3/match.log
