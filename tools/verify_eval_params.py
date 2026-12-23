#!/usr/bin/env python3
"""Check that the engine's eval with an EvalParams file equals the Python
model's prediction (within rounding)."""

import os
import random
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pesto_ref as P  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_params(path):
    v = P.default_vector()
    names = ["pawn", "knight", "bishop", "rook", "queen", "king"]
    off = P._OFFSET
    for line in open(path, encoding="utf-8"):
        s = line.split()
        if not s or s[0].startswith("#"):
            continue
        k, vals = s[0], [int(x) for x in s[1:]]
        if k == "mat_mg":
            v[off["mat_mg"]:off["mat_mg"] + 6] = vals
        elif k == "mat_eg":
            v[off["mat_eg"]:off["mat_eg"] + 6] = vals
        elif k.startswith("pst_mg_"):
            pt = names.index(k[7:])
            v[off["pst_mg"] + pt * 64:off["pst_mg"] + (pt + 1) * 64] = vals
        elif k.startswith("pst_eg_"):
            pt = names.index(k[7:])
            v[off["pst_eg"] + pt * 64:off["pst_eg"] + (pt + 1) * 64] = vals
        elif k == "bishop_pair_mg":
            v[off["bishop_pair_mg"]] = vals[0]
        elif k == "bishop_pair_eg":
            v[off["bishop_pair_eg"]] = vals[0]
        elif k == "passed_mg":
            v[off["passed_mg"]:off["passed_mg"] + 8] = vals
        elif k == "passed_eg":
            v[off["passed_eg"]:off["passed_eg"] + 8] = vals
        elif k == "mob_mg":
            v[off["mob_mg"]:off["mob_mg"] + 4] = vals
        elif k == "mob_eg":
            v[off["mob_eg"]:off["mob_eg"] + 4] = vals
        elif k == "king_danger_mg":
            v[off["king_danger_mg"]:off["king_danger_mg"] + 16] = vals
        elif k == "king_danger_eg":
            v[off["king_danger_eg"]:off["king_danger_eg"] + 16] = vals
        elif k in ("doubled_mg", "doubled_eg", "isolated_mg", "isolated_eg",
                   "rook_semi_mg", "rook_semi_eg", "rook_open_mg", "rook_open_eg",
                   "shield_pawns_mg", "shield_pawns_eg", "shield_active_mg",
                   "shield_active_eg", "threat_pawn_mg", "threat_pawn_eg",
                   "threat_minor_mg", "threat_minor_eg", "tempo",
                   "passed_king_eg", "connected_passer_eg",
                   "rook_behind_passer_eg"):
            v[off[k]] = vals[0]
        else:
            raise SystemExit("unknown key " + k)
    return v


def main():
    pf = sys.argv[1] if len(sys.argv) > 1 else "params/eval_scalars.txt"
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 200
    data = os.path.join(ROOT, "data", "nnue_d10.txt")
    lines = [l.strip() for l in open(data, encoding="utf-8") if l.strip()]
    random.seed(11)
    sample = random.sample(lines, n)
    v = load_params(os.path.join(ROOT, pf))

    exe = os.path.join(ROOT, "build", "nimbus.exe")
    p = subprocess.Popen([exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         text=True, bufsize=1)
    def send(s):
        p.stdin.write(s + "\n")
        p.stdin.flush()

    send("uci")
    while True:
        if p.stdout.readline().startswith("uciok"):
            break
    send("setoption name UseNNUE value false")
    send("setoption name EvalParams value " + os.path.join(ROOT, pf))
    send("isready")
    while True:
        l = p.stdout.readline()
        if "eval params" in l:
            print(l.strip())
        if l.startswith("readyok"):
            break

    bad = 0
    worst = 0.0
    for line in sample:
        fen = " ".join(line.split()[:4])
        send("position fen " + fen + " 0 1")
        send("eval")
        ev = None
        for _ in range(100):
            l = p.stdout.readline()
            if l.startswith("static eval:"):
                ev = int(l.split()[2])
                break
        x, ph = P.features(fen)
        pred = P.predict(x, ph, v)
        exp = pred if fen.split()[1] == "w" else -pred
        d = abs(exp - ev)
        worst = max(worst, d)
        if d > 2.0:
            bad += 1
            if bad <= 3:
                print("MISMATCH", fen, ev, round(exp, 1))
    send("quit")
    print(f"{pf}: mismatches >2cp {bad}/{n}, worst {worst:.1f} cp")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())