#!/usr/bin/env python3
"""Measure PeSTO val_mae on the exact validation split used by train_nnue.py.

Reproduces: files in the --data order, clip +/-1500, rng(seed=7) permutation,
n_val = int(n * 0.05). Feeds each val FEN to the engine with `eval` and
compares the static eval (side-to-move perspective) to the Stockfish label.
"""

import subprocess
import sys

import numpy as np

CLIP_CP = 1500
SEED = 7
VAL_FRAC = 0.05

DATA = [
    "data/nnue_self_v1_h.txt",
    "data/nnue_self_v2.txt",
    "data/nnue_self_v3.txt",
    "data/nnue_self_v4.txt",
]
ENGINE = "build/nimbus.exe"
PARAMS = "params/eval_candidate.txt"


def main():
    fens, targets = [], []
    for path in DATA:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                toks = line.split()
                fens.append(" ".join(toks[:4]))
                targets.append(max(-CLIP_CP, min(CLIP_CP, int(toks[4]))))
    n = len(fens)
    rng = np.random.default_rng(SEED)
    perm = rng.permutation(n)
    n_val = max(1, int(n * VAL_FRAC))
    val_idx = perm[:n_val]
    print(f"total {n}, val {n_val}", flush=True)

    proc = subprocess.Popen(
        [ENGINE], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, text=True, bufsize=1)
    proc.stdin.write("uci\n")
    proc.stdin.write(f"setoption name EvalParams value {PARAMS}\n")
    proc.stdin.write("isready\n")
    while True:
        line = proc.stdout.readline()
        if not line:
            print("engine died during init", file=sys.stderr)
            return 2
        if line.strip() == "readyok":
            break

    errs = []
    sent = 0
    for i, idx in enumerate(val_idx):
        fen = fens[idx]
        proc.stdin.write(f"position fen {fen} 0 1\neval\n")
        sent += 1
        while True:
            line = proc.stdout.readline()
            if not line:
                print("engine died", file=sys.stderr)
                return 2
            if line.startswith("static eval:"):
                cp = int(line.split()[2])
                errs.append(abs(cp - targets[idx]))
                break
        if (i + 1) % 5000 == 0:
            print(f"  {i+1}/{n_val} done", flush=True)

    proc.stdin.write("quit\n")
    proc.wait(timeout=10)

    errs = np.array(errs, dtype=np.float64)
    print(f"PeSTO val_mae: {errs.mean():.1f} cp")
    print(f"median abs err: {np.median(errs):.1f} cp")
    print(f"rmse: {np.sqrt((errs**2).mean()):.1f} cp")
    return 0


if __name__ == "__main__":
    sys.exit(main())
