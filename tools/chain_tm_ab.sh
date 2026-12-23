#!/bin/bash
# Chain: wait for the NNUE v6 A/B to finish, then run the TM A/B:
# Nimbus 3.3 (old time management) vs Nimbus 3.5 (TM fix), TC 180+2.
set -u
cd "$(dirname "$0")/.." || exit 1
LOG=data/tm35_ab_pipeline.log
exec >"$LOG" 2>&1
echo "[tm] start $(date '+%F %T'); waiting for NNUE pipeline"

while ! grep -qE '^\[pipeline\] (A/B finished|ABORT)' data/v6_pipeline.log 2>/dev/null; do
    sleep 60
done
echo "[tm] NNUE pipeline state: $(grep -E '^\[pipeline\]' data/v6_pipeline.log | tail -n 1)"
sleep 30

mkdir -p fishtest_tm35_ab
echo "[tm] match start $(date '+%F %T') 3.3 vs 3.5 TM, TC 180+2, up to 100 games, SPRT 0->20"
python -u tools/fishtest.py --mode self --paired --no-analysis --tc "180+2" \
    --games 100 --seed 7878 --sprt 20 --sprt-elo0 0 \
    --nimbus build/nimbus_33_dtz.exe --nimbus-b build/nimbus_35_tm.exe \
    --nimbus-option EvalParams=params/eval_candidate.txt \
    --b-option EvalParams=params/eval_candidate.txt \
    --a-name "Nimbus 3.3" --b-name "Nimbus 3.5 TM" \
    --outdir fishtest_tm35_ab --log-file fishtest_tm35_ab/match.log
rc=$?
echo "[tm] match finished rc=$rc $(date '+%F %T')"
tail -n 6 fishtest_tm35_ab/match.log
