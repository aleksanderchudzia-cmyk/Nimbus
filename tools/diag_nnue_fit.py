#!/usr/bin/env python3
"""Diagnose how well the exported NNUE net fits Stockfish labels compared
with the hand-tuned PeSTO evaluation on the same positions.

For a sample of nnue_self_v3 lines, runs the engine's `eval` command twice
(UseNNUE=false and true) and reports correlation, MAE and regression slope
against the recorded Stockfish score (side-to-move perspective).
"""
import argparse
import subprocess
import sys

import numpy as np

ROOT = "C:/Users/Komputer/Documents/Qoder/2026-12-03/1a9593c7/nimbus"


def sample(path, count):
    fens, labels = [], []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            toks = line.split()
            if len(toks) < 5:
                continue
            try:
                cp = int(toks[4])
            except ValueError:
                continue
            fens.append(" ".join(toks[:4]) + " 0 1")
            labels.append(cp)
    step = max(1, len(fens) // count)
    return fens[::step][:count], labels[::step][:count]


def run_eval(engine, net, fens, use_nnue):
    script = ["uci", "setoption name UseNNUE value %s" % ("true" if use_nnue else "false"),
              "setoption name EvalFile value %s" % net,
              "setoption name EvalParams value params/eval_candidate.txt", "isready"]
    for fen in fens:
        script += ["position fen " + fen, "eval"]
    script.append("quit")
    r = subprocess.run([engine], input="\n".join(script) + "\n",
                       capture_output=True, text=True, cwd=ROOT)
    out = [ln for ln in (r.stdout + r.stderr).splitlines() if "static eval:" in ln]
    if len(out) != len(fens):
        print("parser: got %d static evals for %d fens" % (len(out), len(fens)))
        sys.exit(1)
    return np.array([int(ln.split("static eval:")[1].split("cp")[0]) for ln in out])


def stats(name, pred, labels):
    corr = float(np.corrcoef(pred, labels)[0, 1])
    mae = float(np.mean(np.abs(pred - labels)))
    slope = float(np.polyfit(labels, pred, 1)[0])
    print("%-8s corr %+0.3f  MAE %6.1f cp  slope %.2f  std %5.0f (labels %5.0f)"
          % (name, corr, mae, slope, pred.std(), labels.std()))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--net", default="nets/nimbus_v8.nnue")
    ap.add_argument("--engine", default="build/nimbus_nnue64.exe")
    ap.add_argument("--data", default="data/nnue_self_v3.txt")
    ap.add_argument("--count", type=int, default=300)
    args = ap.parse_args()

    fens, labels = sample(args.data, args.count)
    labels = np.array(labels)
    nnue = run_eval(args.engine, args.net, fens, True)
    pesto = run_eval(args.engine, args.net, fens, False)
    print("positions %d from %s" % (len(fens), args.data))
    stats("NNUE", nnue, labels)
    stats("PeSTO", pesto, labels)
    # how much do the two engines agree with each other?
    print("NNUE vs PeSTO corr %+0.3f  mean |diff| %.0f cp"
          % (float(np.corrcoef(nnue, pesto)[0, 1]), float(np.mean(np.abs(nnue - pesto)))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
