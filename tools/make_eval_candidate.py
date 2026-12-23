#!/usr/bin/env python3
"""Assemble the SPSA-tuned eval params file from the current theta state.

Usage:
    python tools/make_eval_candidate.py [--base params/eval_candidate.txt]
                                        [--out params/eval_spsa_tuned.txt]
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import spsa  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base", default=spsa.DEFAULT_EVAL_BASE)
    ap.add_argument("--out", default=os.path.join(ROOT, "params", "eval_spsa_tuned.txt"))
    args = ap.parse_args()

    st = spsa.load_state()
    theta = st["theta"]
    spsa.write_eval(args.out, args.base, theta, spsa.EVAL_PARAMS)

    print(f"iters: {st['iters']}")
    base_vals = {}
    with open(args.base, encoding="utf-8") as fh:
        for line in fh:
            tok = line.split()
            if tok and not tok[0].startswith("#"):
                base_vals[tok[0]] = tok[1] if len(tok) > 1 else ""
    print(f"{'param':18s} {'start':>6s} {'tuned':>6s} {'delta':>6s}")
    for name, start, c, step, lo, hi in spsa.EVAL_PARAMS:
        cur = int(theta[name])
        old = base_vals.get(name, "-")
        try:
            delta = cur - int(old)
            dstr = f"{delta:+d}"
        except ValueError:
            dstr = "new"
        print(f"{name:18s} {old:>6s} {cur:6d} {dstr:>6s}")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
