#!/usr/bin/env python3
"""Compare the C++ NNUE forward pass against the Python reference bit-for-bit.

Runs the engine's `eval` command on FENs sampled from a data file and checks
that `nnue eval:` matches tools/train_nnue.py quantized_predict exactly.
"""
import argparse
import subprocess
import sys

import numpy as np

import train_nnue as tn

ROOT = tn.os.path.dirname(tn.os.path.dirname(tn.os.path.abspath(__file__)))


def load_net(path):
    with open(path, "rb") as fh:
        magic = fh.read(8)
        assert magic == b"NMBNUE4\x00", magic
        hdr = np.frombuffer(fh.read(44), dtype="<i4")
        (version, in_features, h1, h2, s1, s2, shift12, s3, out_cp, out_div,
         n_buckets) = [int(x) for x in hdr]
        assert (s1, s2, shift12, s3, out_cp, out_div) == (
            tn.S1, tn.S2, tn.SHIFT12, tn.S3, tn.OUT_CP, tn.OUT_DIV), "scale header"
        th = np.frombuffer(fh.read(4 * (n_buckets - 1)), dtype="<i4").tolist()
        w1 = np.frombuffer(fh.read(2 * h1 * in_features), "<i2").reshape(h1, in_features)
        b1 = np.frombuffer(fh.read(4 * h1), "<i4")
        w2 = np.frombuffer(fh.read(h2 * h1), "<i1").reshape(h2, h1).T.copy()
        b2 = np.frombuffer(fh.read(4 * h2), "<i4")
        w3 = np.frombuffer(fh.read(2 * n_buckets * h2), "<i2").reshape(n_buckets, h2)
        b3 = np.frombuffer(fh.read(4 * n_buckets), "<i4")
        assert fh.read(1) == b"", "trailing bytes in net"
    W1q = np.zeros((in_features + 1, h1), dtype=np.int16)
    W1q[:in_features] = w1.T
    return [W1q, b1.astype(np.int32), w2, b2.astype(np.int32),
            w3, b3.astype(np.int32)], th, n_buckets, (h1, h2, in_features)


def sample_fens(path, count):
    lines = []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            fen = line.split("|")[0].strip()
            if fen.count("/") == 7:
                lines.append(fen)
    if not lines:
        return []
    step = max(1, len(lines) // count)
    return lines[::step][:count]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--net", default="nets/nimbus_v8.nnue")
    ap.add_argument("--engine", default="build/nimbus_nnue64.exe")
    ap.add_argument("--data", default="data/nnue_self_v3.txt")
    ap.add_argument("--count", type=int, default=60)
    args = ap.parse_args()

    qparams, th, n_buckets, shape = load_net(args.net)
    h1, h2, in_features = shape
    fens = sample_fens(args.data, args.count)
    if not fens:
        print("no fens sampled")
        return 1

    features = "halfkp" if in_features == 40960 else "kp768"
    feats, buckets = [], []
    for fen in fens:
        per = tn.parse_fen_features(fen, features)
        f = per[0]
        feats.append(f + [in_features] * (32 - len(f)))
        buckets.append(tn.bucket_of_fen(fen, n_buckets))
    py = tn.quantized_predict(qparams, np.array(feats, np.int32)[:, None, :],
                              np.array(buckets), chunk=1024)

    script = ["uci", "setoption name UseNNUE value true",
              "setoption name EvalFile value %s" % args.net, "isready"]
    for fen in fens:
        script += ["position fen " + fen, "eval"]
    script.append("quit")
    r = subprocess.run([args.engine], input="\n".join(script) + "\n",
                       capture_output=True, text=True, cwd=ROOT)
    lines = [ln for ln in (r.stdout + r.stderr).splitlines()
             if "nnue eval:" in ln]
    if len(lines) != len(fens):
        print("parser: got %d nnue eval lines for %d fens" % (len(lines), len(fens)))
        print((r.stdout + r.stderr)[:800])
        return 1
    eng = [int(ln.split("nnue eval:")[1].split("cp")[0]) for ln in lines]

    diffs = [int(p) - e for p, e in zip(py, eng)]
    bad = [(i, fens[i], int(py[i]), eng[i]) for i in range(len(fens)) if diffs[i]]
    print("net %s: features=%s h1=%d h2=%d buckets=%d th=%s"
          % (args.net, features, h1, h2, n_buckets, th))
    print("compared %d positions, mismatches %d, max |diff| %d"
          % (len(fens), len(bad), max(abs(x) for x in diffs)))
    for row in bad[:10]:
        print("  MISMATCH:", row)
    return 0 if not bad else 2


if __name__ == "__main__":
    sys.exit(main())
