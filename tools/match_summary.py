#!/usr/bin/env python3
"""Readable verdict for a fishtest log: score %, Elo diff with 95% CI, verdict.

Game lines look like "  game 7: 1-0 in 123 plies (...)". Results are printed
from White's view; odd game numbers have A as White (fishtest convention).
Paired openings make games correlated, so the CI is slightly optimistic.
"""

import argparse
import math
import re
import sys


def parse(path):
    wins = losses = draws = 0
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            m = re.match(r"\s*game (\d+): (1-0|0-1|1/2-1/2)", line)
            if not m:
                continue
            n, res = int(m.group(1)), m.group(2)
            a_white = n % 2 == 1
            if res == "1/2-1/2":
                draws += 1
            elif (res == "1-0") == a_white:
                wins += 1
            else:
                losses += 1
    return wins, losses, draws


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("logs", nargs="+", help="fishtest log files")
    ap.add_argument("--a-name", default="A")
    ap.add_argument("--b-name", default="B")
    args = ap.parse_args()

    for path in args.logs:
        w, l, d = parse(path)
        n = w + l + d
        if n == 0:
            print(f"{path}: no games")
            continue
        s = (w + 0.5 * d) / n
        # per-game score variance (1 / 0.5 / 0)
        var = (w * (1 - s) ** 2 + d * (0.5 - s) ** 2 + l * s ** 2) / max(1, n - 1)
        se = math.sqrt(var / n)
        lo, hi = max(0.0, s - 1.96 * se), min(1.0, s + 1.96 * se)

        def elo(x):
            x = min(max(x, 1e-6), 1 - 1e-6)
            return 400.0 * math.log10(x / (1 - x))

        elo_s, elo_lo, elo_hi = elo(s), elo(lo), elo(hi)
        if lo > 0.5:
            verdict = f"{args.a_name} LEPSZE (przedział nie obejmuje remisu)"
        elif hi < 0.5:
            verdict = f"{args.b_name} LEPSZE (przedział nie obejmuje remisu)"
        else:
            verdict = "NIEROZSTRZYGNIĘTE (przedział obejmuje remis)"
        print(f"{path}")
        print(f"  {n} partii: {args.a_name} {w}W-{l}L-{d}D  =  {100 * s:.1f}%")
        print(f"  wynik: STARY {args.a_name} {100 * s:.1f}%   |   "
              f"NOWY {args.b_name} {100 * (1 - s):.1f}%")
        print(f"  Elo {args.a_name} vs {args.b_name}: {elo_s:+.0f}  "
              f"(95% CI: {elo_lo:+.0f} .. {elo_hi:+.0f})")
        print(f"  WERDYKT: {verdict}")


if __name__ == "__main__":
    sys.exit(main())
