#!/usr/bin/env python3
"""Train a small NNUE evaluation net (kp768, two hidden layers, optional
output buckets) and export it to the binary format loaded by src/nnue.cpp.

Input data: lines of "FEN4 cp [result]" produced by tools/gen_nnue_data.py,
where cp is the Stockfish score from the side to move's perspective and the
optional result (1, 0.5, 0) is the game outcome from the same perspective.

Loss: blended WDL/score in probability space --
    p_target = lambda * result + (1 - lambda) * sigmoid(k * sf_cp),
    p_pred   = sigmoid(k * net_cp), BCE(p_target, p_pred)
with k = ln(10)/400 (Elo-style score curve). Files without results fall back
to Huber regression on cp. Optional colour mirroring doubles each batch.

Feature sets (--features):
  kp768   : (relative colour, piece type, square)              -> 768 inputs (v1)
  halfkp  : (own-king square, relative colour, piece type, sq) -> 40960 inputs (v2)
  halfkp2 : same as halfkp but both perspectives (side to move and opponent)
            are concatenated before layer 2                      -> 40960 inputs (v3)
Kings are features in kp768 but only select the "king bucket" in halfkp*/halfkp2.

Quantization scheme (fixed, mirrored in C++):
  layer1: int16 weights, scale S1, accumulator int32, activation clamp 0..8192
  layer2: int8  weights, scale S2, acc >> SHIFT12, activation clamp 0..32767
  output: int16 weights per bucket, scale S3, cp = out * OUT_CP / OUT_DIV

Output buckets (--buckets): the output head is selected by the number of
pieces on the board (both sides). 4 buckets split at 29/25/21 pieces.
"""

import argparse
import math
import os
import struct
import sys
import time

import numpy as np

IN_KP768 = 768
HK_PLANES = 2 * 5 * 64       # relative colour x {P,N,B,R,Q} x square
IN_HALFKP = 64 * HK_PLANES   # one block per own-king square
H1 = 512
H2 = 64  # may be overridden by --h2
S1 = 1024
S2 = 128
SHIFT12 = 7  # keeps a2 in 1/1024 pawn units (was 17 = whole pawns, huge noise)
S3 = 1024
OUT_CP = 100
OUT_DIV = 1 << 20  # a2 (1024-ths) * W3 (x1024) -> cp
ACT1 = 8192.0 / S1  # 8.0, matches the int16 accumulator clamp 0..8192
ACT2 = 8192.0       # effectively unclipped
A2_MAX_INT = 32767  # matches engine ActMax2 (32.0 pawns in S1 units)
CLIP_CP = 1500
K_CP = math.log(10.0) / 400.0  # win-probability slope per centipawn

# Descending piece-count splits for the output heads (must match the C++ side).
BUCKET_THRESHOLDS = {4: [29, 25, 21], 8: [29, 27, 25, 23, 21, 17, 13]}

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def bucket_of_fen(fen, n_buckets):
    if n_buckets == 1:
        return 0
    pc = sum(1 for ch in fen.split()[0] if ch.isalpha())
    for i, t in enumerate(BUCKET_THRESHOLDS[n_buckets]):
        if pc >= t:
            return i
    return n_buckets - 1


def build_mirror(features, n_features):
    """Colour mirror: swap own/opponent and flip vertically (augmentation)."""
    mir = np.arange(n_features + 1, dtype=np.int32)
    if features in ("halfkp", "halfkp2"):
        for f in range(n_features):
            k = f // HK_PLANES
            rel, pi = divmod((f % HK_PLANES) // 64, 5)
            sq = f % 64
            mir[f] = (k ^ 56) * HK_PLANES + ((1 - rel) * 5 + pi) * 64 + (sq ^ 56)
    else:
        for f in range(n_features):
            color = f // 384
            pt = (f % 384) // 64
            sq = f % 64
            mir[f] = ((1 - color) * 6 + pt) * 64 + (sq ^ 56)
    return mir


def _feats_one_persp(board, persp_is_white, features):
    """Feature list for a single perspective (own pieces -> rel colour 0)."""
    feats = []
    if features in ("halfkp", "halfkp2"):
        ksq = next(sq for sq, ch in board.items()
                   if ch == ("K" if persp_is_white else "k"))
        krel = ksq if persp_is_white else (ksq ^ 56)
        for sq, ch in board.items():
            if ch.upper() == "K":
                continue
            color = 0 if ch.isupper() == persp_is_white else 1
            pi = "PNBRQ".index(ch.upper())
            psq = sq if persp_is_white else (sq ^ 56)
            feats.append(krel * HK_PLANES + (color * 5 + pi) * 64 + psq)
    else:  # kp768
        for sq, ch in board.items():
            color = 0 if ch.isupper() == persp_is_white else 1
            pt = "PNBRQK".index(ch.upper())
            fsq = sq if persp_is_white else (sq ^ 56)
            feats.append((color * 6 + pt) * 64 + fsq)
    return feats


def parse_fen_features(fen, features):
    """Return one feature list per perspective (1 for kp768/halfkp, 2 for halfkp2).

    Perspective 0 is the side to move, perspective 1 (halfkp2) the opponent.
    """
    board = {}
    rank, file = 7, 0
    for ch in fen.split()[0]:
        if ch == "/":
            rank -= 1
            file = 0
        elif ch.isdigit():
            file += int(ch)
        else:
            board[rank * 8 + file] = ch
            file += 1
    stm_white = fen.split()[1] == "w"
    if features == "halfkp2":
        persps = [stm_white, not stm_white]
    else:
        persps = [stm_white]
    out = []
    for pw in persps:
        fs = _feats_one_persp(board, pw, features)
        assert len(fs) <= 32, f"too many pieces: {fen}"
        out.append(fs)
    return out


def _count_lines(path):
    n = 0
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            s = line.strip()
            if s and not s.startswith("#"):
                n += 1
    return n


def load_data(path, features, max_positions=0, seed=0, n_buckets=1):
    n_features = IN_KP768 if features == "kp768" else IN_HALFKP
    n_persp = 2 if features == "halfkp2" else 1
    total = _count_lines(path)
    keep = None
    if max_positions and total > max_positions:
        rng = np.random.default_rng(seed)
        keep = set(int(i) for i in rng.choice(total, max_positions, replace=False))
    n = max_positions if keep is not None else total
    # pad slots -> zero row of W1
    feat_arr = np.full((n, n_persp, 32), n_features, dtype=np.int32)
    targets = np.empty(n, dtype=np.float32)
    results = np.full(n, -1.0, dtype=np.float32)  # -1 = game result unknown
    buckets = np.empty(n, dtype=np.int16)
    row = src = 0
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if keep is not None and src not in keep:
                src += 1
                continue
            src += 1
            toks = line.split()
            fen = " ".join(toks[:4])
            persp_feats = parse_fen_features(fen, features)
            for p, fs in enumerate(persp_feats):
                feat_arr[row, p, :len(fs)] = fs
            targets[row] = max(-CLIP_CP, min(CLIP_CP, int(toks[4]))) / 100.0
            if len(toks) > 5:
                results[row] = float(toks[5])
            buckets[row] = bucket_of_fen(fen, n_buckets)
            row += 1
    return feat_arr[:row], targets[:row], results[:row], buckets[:row]


def init_params(rng, n_features, n_persp, n_buckets=1):
    W1 = rng.normal(0, np.sqrt(2.0 / n_features),
                    (n_features + 1, H1)).astype(np.float32)
    W1[n_features] = 0.0
    b1 = np.zeros(H1, dtype=np.float32)
    W2 = rng.normal(0, np.sqrt(2.0 / H1), (H1 * n_persp, H2)).astype(np.float32)
    b2 = np.zeros(H2, dtype=np.float32)
    W3 = rng.normal(0, np.sqrt(1.0 / H2), (n_buckets, H2)).astype(np.float32)
    b3 = np.zeros(n_buckets, dtype=np.float32)
    return [W1, b1, W2, b2, W3, b3]


def forward(params, feats, bucket_ids):
    W1, b1, W2, b2, W3, b3 = params
    # feats: (B, n_persp, 32) -> per-perspective accumulator (B, n_persp, H1)
    z1 = W1[feats].sum(axis=2) + b1
    a1 = np.clip(z1, 0.0, ACT1)
    a1f = a1.reshape(a1.shape[0], -1)      # concat perspectives -> (B, n_persp*H1)
    z2 = a1f @ W2 + b2
    a2 = np.clip(z2, 0.0, ACT2)
    W3sel = W3[bucket_ids]                 # (B, H2): head picked per position
    out = np.einsum("ij,ij->i", a2, W3sel) + b3[bucket_ids]
    return z1, a1f, z2, a2, out


def backward(params, feats, grads, z1, a1f, z2, a2, g_out, n_features,
             bucket_ids):
    W1, b1, W2, b2, W3, b3 = params
    B = feats.shape[0]

    for b in range(W3.shape[0]):
        m = bucket_ids == b
        if m.any():
            grads[4][b] += a2[m].T @ g_out[m] / B
            grads[5][b] += g_out[m].sum() / B

    g_a2 = g_out[:, None] * W3[bucket_ids]
    g_z2 = g_a2 * (z2 > 0.0) * (z2 < ACT2)
    grads[2][:] += a1f.T @ g_z2 / B
    grads[3][:] += g_z2.mean(axis=0)

    g_a1 = (g_z2 @ W2.T).reshape(z1.shape)   # (B, n_persp, H1)
    g_z1 = g_a1 * (z1 > 0.0) * (z1 < ACT1)

    # Scatter-add rows of g_z1 into W1 by feature index.
    k = feats.shape[-1]
    flat_idx = feats.reshape(-1)                       # (B*n_persp*k,)
    flat_grad = np.repeat(g_z1.reshape(-1, g_z1.shape[-1]), k, axis=0)
    order = np.argsort(flat_idx, kind="stable")
    sorted_idx = flat_idx[order]
    uniq, starts = np.unique(sorted_idx, return_index=True)
    sums = np.add.reduceat(flat_grad[order], starts, axis=0)
    grads[0][uniq] += sums / B
    grads[0][n_features] = 0.0
    grads[1][:] += g_z1.reshape(-1, g_z1.shape[-1]).mean(axis=0)


def loss_and_grad(out, t, z, lam, delta):
    """Blended WDL/score loss and its gradient wrt the net output (pawns)."""
    out_cp = out * 100.0
    g = np.zeros_like(out)
    loss_sum = 0.0
    mask_r = z >= 0.0
    if lam > 0.0 and mask_r.any():
        p_pred = 1.0 / (1.0 + np.exp(-K_CP * out_cp[mask_r]))
        p_score = 1.0 / (1.0 + np.exp(-K_CP * (t[mask_r] * 100.0)))
        p_t = np.clip(lam * z[mask_r] + (1.0 - lam) * p_score, 1e-4, 1.0 - 1e-4)
        p_pred_c = np.clip(p_pred, 1e-4, 1.0 - 1e-4)
        loss_sum += float(
            -(p_t * np.log(p_pred_c) + (1.0 - p_t) * np.log(1.0 - p_pred_c)).sum()
            * 100.0)
        g[mask_r] = (p_pred - p_t) * K_CP * 100.0
    mask_h = ~mask_r if lam > 0.0 else np.ones_like(mask_r)
    if mask_h.any():
        err_cp = (out - t)[mask_h] * 100.0
        huber = np.where(np.abs(err_cp) <= delta,
                         0.5 * err_cp ** 2,
                         delta * (np.abs(err_cp) - 0.5 * delta))
        loss_sum += float(huber.sum())
        g[mask_h] = np.clip(err_cp, -delta, delta) * 100.0
    return g, loss_sum


def quantize(params):
    W1, b1, W2, b2, W3, b3 = params
    W1q = np.clip(np.round(W1 * S1), -32767, 32767).astype(np.int16)
    b1q = np.round(b1 * S1).astype(np.int32)
    W2q = np.clip(np.round(W2 * S2), -127, 127).astype(np.int8)
    b2q = np.round(b2 * S1 * S2).astype(np.int32)
    W3q = np.clip(np.round(W3 * S3), -32767, 32767).astype(np.int16)
    # a2 is in S1 units, W3 in S3 units: the bias must enter at S1*S3 so that
    # the OUT_DIV (= S1*S3) scaling turns it back into centipawns.
    b3q = np.round(b3 * S1 * S3).astype(np.int32)
    clipped_w2 = float(np.mean(np.abs(W2) * S2 > 127))
    return [W1q, b1q, W2q, b2q, W3q, b3q], clipped_w2


def quantized_predict(qparams, feats, bucket_ids, chunk=16384):
    W1q, b1q, W2q, b2q, W3q, b3q = qparams
    out = np.empty(len(feats), dtype=np.int64)
    for start in range(0, len(feats), chunk):
        fb = feats[start:start + chunk].astype(np.int64)     # (c, n_persp, 32)
        bb = bucket_ids[start:start + chunk]
        acc = b1q[None, None, :] + W1q[fb].sum(axis=2)       # (c, n_persp, H1)
        a1 = np.clip(acc, 0, 8192).reshape(acc.shape[0], -1)
        s2 = a1 @ W2q.astype(np.int64) + b2q[None, :]
        a2 = np.clip((s2 + (1 << (SHIFT12 - 1))) >> SHIFT12, 0, A2_MAX_INT)
        o = np.einsum("ij,ij->i", a2, W3q[bb].astype(np.int64)) + b3q[bb]
        # C++ integer division truncates toward zero; mirror that here.
        out[start:start + chunk] = np.trunc((o * OUT_CP + OUT_DIV // 2) / OUT_DIV)
    return out


def save_float_checkpoint(path, params, features, n_buckets):
    W1, b1, W2, b2, W3, b3 = params
    np.savez(path, W1=W1, b1=b1, W2=W2, b2=b2, W3=W3, b3=b3,
             features=np.array(features), buckets=np.array(n_buckets))


def load_float_checkpoint(path):
    z = np.load(path)
    params = [z[k].astype(np.float32)
              for k in ("W1", "b1", "W2", "b2", "W3", "b3")]
    return params, str(z["features"]), int(z["buckets"])


def load_nnue_as_float(path):
    """Dequantize an exported .nnue file back into float training params."""
    with open(path, "rb") as fh:
        magic = fh.read(8)
        if magic not in (b"NMBNUE1\x00", b"NMBNUE4\x00"):
            raise ValueError(f"{path}: not a Nimbus net")
        version = struct.unpack("<i", fh.read(4))[0]
        n_rest = 10 if version == 4 else 9
        hdr = struct.unpack(f"<{n_rest}i", fh.read(4 * n_rest))
        if version == 4:
            (n_input, h1, h2, s1, s2, _shift12, s3, _out_cp, _out_div,
             n_buckets) = hdr
        else:
            n_input, h1, h2, s1, s2, _shift12, s3, _out_cp, _out_div = hdr
            n_buckets = 1
        if version == 4 and n_buckets > 1:
            fh.read(4 * (n_buckets - 1))  # bucket thresholds, not needed
        features = "kp768" if n_input == IN_KP768 else "halfkp"
        W1 = np.frombuffer(fh.read(2 * h1 * n_input), dtype="<i2")
        W1 = W1.reshape(h1, n_input).T  # file layout is [H1][IN]
        b1 = np.frombuffer(fh.read(4 * h1), dtype="<i4")
        W2 = np.frombuffer(fh.read(h2 * h1), dtype=np.int8).reshape(h2, h1)
        b2 = np.frombuffer(fh.read(4 * h2), dtype="<i4")
        W3 = np.frombuffer(fh.read(2 * n_buckets * h2), dtype="<i2")
        W3 = W3.reshape(n_buckets, h2)
        b3 = np.frombuffer(fh.read(4 * n_buckets), dtype="<i4")
    W1f = np.zeros((n_input + 1, h1), dtype=np.float32)
    W1f[:-1] = W1.astype(np.float32) / s1
    params = [W1f,
              b1.astype(np.float32) / s1,
              W2.T.astype(np.float32) / s2,
              b2.astype(np.float32) / float(s1 * s2),
              W3.astype(np.float32) / s3,
              b3.astype(np.float32) / float(s1 * s3)]
    return params, features, n_buckets


def export_net(path, qparams, features, n_buckets):
    W1q, b1q, W2q, b2q, W3q, b3q = qparams
    magic, version = b"NMBNUE4\x00", 4
    n_features = IN_KP768 if features == "kp768" else IN_HALFKP
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    thresholds = BUCKET_THRESHOLDS[n_buckets] if n_buckets > 1 else []
    with open(path, "wb") as fh:
        fh.write(magic)
        for v in (version, n_features, H1, H2, S1, S2, SHIFT12, S3,
                  OUT_CP, OUT_DIV, n_buckets):
            fh.write(struct.pack("<i", v))
        for t in thresholds:
            fh.write(struct.pack("<i", t))
        fh.write(W1q[:-1].T.astype("<i2").tobytes())     # [H1][IN], pad row dropped
        fh.write(b1q.astype("<i4").tobytes())
        fh.write(W2q.T.astype("<i1").tobytes())          # [H2][H1]
        fh.write(b2q.astype("<i4").tobytes())
        fh.write(W3q.astype("<i2").tobytes())            # [n_buckets][H2]
        fh.write(b3q.astype("<i4").tobytes())            # [n_buckets]


def main():
    global H2
    ap = argparse.ArgumentParser(description="Train Nimbus NNUE")
    ap.add_argument("--features", choices=["kp768", "halfkp", "halfkp2"],
                    default="kp768",
                    help="feature set / network format written to the .nnue file")
    ap.add_argument("--data", default=os.path.join(ROOT, "data", "nnue_data.txt"))
    ap.add_argument("--out", default=os.path.join(ROOT, "nets", "nimbus.nnue"))
    ap.add_argument("--epochs", type=int, default=18)
    ap.add_argument("--batch", type=int, default=512)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--lr-final", type=float, default=1e-4)
    ap.add_argument("--delta-cp", type=float, default=200.0, help="Huber delta")
    ap.add_argument("--lambda-result", type=float, default=0.7,
                    help="weight of the game result in the blended target "
                         "(0 = pure SF-score regression)")
    ap.add_argument("--h2", type=int, default=H2,
                    help="width of the second hidden layer")
    ap.add_argument("--buckets", type=int, choices=[1, 4, 8], default=1,
                    help="output heads selected by piece count "
                         "(4 = 29/25/21, 8 = 29/27/25/23/21/17/13)")
    ap.add_argument("--swa-epochs", type=int, default=0,
                    help="average float weights over the last N epochs and "
                         "export the average if its quantized MAE beats the "
                         "best single epoch (0 = off)")
    ap.add_argument("--sample-result-boost", type=float, default=1.0,
                    help="oversample positions with a known game result this "
                         "many times per epoch")
    ap.add_argument("--no-mirror", dest="mirror", action="store_false",
                    help="disable colour-mirrored batch augmentation")
    ap.add_argument("--val-frac", type=float, default=0.05)
    ap.add_argument("--max-positions", type=int, default=0)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--resume", default="",
                    help="warm start from a saved float checkpoint (.npz) or "
                         "an exported net (.nnue, dequantized)")
    args = ap.parse_args()
    H2 = args.h2

    n_features = IN_KP768 if args.features == "kp768" else IN_HALFKP
    n_persp = 2 if args.features == "halfkp2" else 1
    mirror = build_mirror(args.features, n_features)

    if not os.path.exists(args.data.split(",")[0]):
        print(f"error: data file not found: {args.data}", file=sys.stderr)
        return 2

    t0 = time.time()
    paths = [p for p in args.data.split(",") if p]
    for p in paths:
        if not os.path.exists(p):
            print(f"error: data file not found: {p}", file=sys.stderr)
            return 2
    if len(paths) == 1:
        feats, targets, results, buckets = load_data(
            paths[0], args.features, args.max_positions, args.seed,
            args.buckets)
    else:
        parts = [load_data(p, args.features, 0, args.seed + i, args.buckets)
                 for i, p in enumerate(paths)]
        feats = np.concatenate([x[0] for x in parts])
        targets = np.concatenate([x[1] for x in parts])
        results = np.concatenate([x[2] for x in parts])
        buckets = np.concatenate([x[3] for x in parts])
        if args.max_positions and len(feats) > args.max_positions:
            keep = np.random.default_rng(args.seed).choice(
                len(feats), args.max_positions, replace=False)
            feats, targets = feats[keep], targets[keep]
            results, buckets = results[keep], buckets[keep]
    n = len(feats)
    if n < 1000:
        print(f"error: too few positions ({n})", file=sys.stderr)
        return 2
    known = float(np.mean(results >= 0.0))
    lam = args.lambda_result if known > 0.0 else 0.0
    if args.lambda_result > 0.0 and known == 0.0:
        print("note: no game results in data, falling back to Huber regression")
    rng = np.random.default_rng(args.seed)
    perm = rng.permutation(n)
    n_val = max(1, int(n * args.val_frac))
    val_idx, train_idx = perm[:n_val], perm[n_val:]
    f_val, t_val, b_val = feats[val_idx], targets[val_idx], buckets[val_idx]
    tr_rows = train_idx
    boost = max(1, int(round(args.sample_result_boost)))
    if boost > 1:
        extra = np.flatnonzero(results[train_idx] >= 0.0)
        if len(extra):
            tr_rows = np.concatenate(
                [train_idx] + [np.repeat(train_idx[extra], boost - 1)])
    f_tr, t_tr = feats[tr_rows], targets[tr_rows]
    z_tr, b_tr = results[tr_rows], buckets[tr_rows]
    print(f"loaded {n} positions ({len(train_idx)} train, {n_val} val, "
          f"{100 * known:.0f}% with results, {len(tr_rows)} samples/epoch) "
          f"in {time.time() - t0:.1f}s",
          flush=True)

    params = init_params(rng, n_features, n_persp, args.buckets)
    if args.resume:
        try:
            if args.resume.endswith(".npz"):
                loaded, rf, rb = load_float_checkpoint(args.resume)
            else:
                loaded, rf, rb = load_nnue_as_float(args.resume)
        except (OSError, ValueError, KeyError) as exc:
            print(f"error: cannot resume from {args.resume}: {exc}",
                  file=sys.stderr)
            return 2
        if rf != args.features:
            print(f"error: {args.resume} is {rf}, run is {args.features}",
                  file=sys.stderr)
            return 2
        if any(a.shape != b.shape for a, b in zip(loaded[:4], params[:4])):
            print(f"error: {args.resume} weight shapes do not match this run",
                  file=sys.stderr)
            return 2
        if rb != args.buckets:
            # Warm start body layers only; the output heads change shape.
            params = loaded[:4] + params[4:]
            print(f"resumed W1/W2 from {args.resume} ({rb} buckets), "
                  f"re-initialised output heads for {args.buckets} buckets",
                  flush=True)
        else:
            params = loaded
            print(f"resumed weights from {args.resume}", flush=True)
    grads = [np.zeros_like(p) for p in params]
    m = [np.zeros_like(p) for p in params]
    v = [np.zeros_like(p) for p in params]
    beta1, beta2, eps = 0.9, 0.999, 1e-8
    step = 0
    best_val = float("inf")
    best_q = None
    best_params = None
    swa_params = None
    swa_n = 0
    swa_first = args.epochs - args.swa_epochs if args.swa_epochs > 0 else None

    for epoch in range(args.epochs):
        lr = args.lr * (args.lr_final / args.lr) ** (epoch / max(1, args.epochs - 1))
        order = rng.permutation(len(tr_rows))
        ep_loss = 0.0
        ep_n = 0
        t_ep = time.time()

        for start in range(0, len(order), args.batch):
            idx = order[start:start + args.batch]
            fb, tb, zb, bb = f_tr[idx], t_tr[idx], z_tr[idx], b_tr[idx]
            if args.mirror:
                # Colour flip also swaps which perspective is side to move;
                # the piece count (and thus the output head) is unchanged.
                fb = np.concatenate([fb, mirror[fb[:, ::-1, :]]])
                tb = np.concatenate([tb, -tb])
                zb = np.concatenate([zb, np.where(zb >= 0.0, 1.0 - zb, -1.0)])
                bb = np.concatenate([bb, bb])
            z1, a1, z2, a2, out = forward(params, fb, bb)
            g_out, batch_loss = loss_and_grad(out, tb, zb, lam, args.delta_cp)
            ep_loss += batch_loss
            ep_n += len(idx)

            for g in grads:
                g.fill(0.0)
            backward(params, fb, grads, z1, a1, z2, a2, g_out, n_features, bb)

            step += 1
            bias_c1 = 1 - beta1 ** step
            bias_c2 = 1 - beta2 ** step
            for i, p in enumerate(params):
                m[i] = beta1 * m[i] + (1 - beta1) * grads[i]
                v[i] = beta2 * v[i] + (1 - beta2) * grads[i] ** 2
                p -= lr * (m[i] / bias_c1) / (np.sqrt(v[i] / bias_c2) + eps)

        val_out = np.concatenate([
            forward(params, f_val[i:i + 16384], b_val[i:i + 16384])[4]
            for i in range(0, len(f_val), 16384)
        ])
        val_mae = float(np.mean(np.abs(val_out - t_val)) * 100.0)
        q = quantize(params)
        q_pred = quantized_predict(q[0], f_val, b_val)
        q_mae = float(np.mean(np.abs(q_pred - np.round(t_val * 100.0))))
        btxt = ""
        if args.buckets > 1:
            parts = []
            for b in range(args.buckets):
                mb = b_val == b
                if mb.any():
                    parts.append(f"{float(np.mean(np.abs(q_pred[mb] - np.round(t_val[mb] * 100.0)))):.1f}")
            btxt = f" bucket_mae {'/'.join(parts)}cp"
        marker = ""
        if q_mae < best_val:
            best_val = q_mae
            best_q = q[0]
            best_params = [p.copy() for p in params]
            marker = " *"
            # Checkpoint: keep the best-so-far net on disk after every
            # improvement, so an interrupted run never loses progress.
            export_net(args.out, best_q, args.features, args.buckets)
            save_float_checkpoint(args.out + ".float.npz", params,
                                  args.features, args.buckets)
        print(f"epoch {epoch + 1:2d}/{args.epochs} lr {lr:.1e} "
              f"train {ep_loss / ep_n:.0f} val_mae {val_mae:.1f}cp "
              f"quant_mae {q_mae:.1f}cp{btxt} ({time.time() - t_ep:.0f}s){marker}",
              flush=True)
        if swa_first is not None and epoch >= swa_first:
            if swa_params is None:
                swa_params = [p.astype(np.float64).copy() for p in params]
            else:
                for a, p in zip(swa_params, params):
                    a += p
            swa_n += 1

    if swa_params is not None and swa_n > 0:
        avg = [(a / swa_n).astype(np.float32) for a in swa_params]
        swa_out = np.concatenate([
            forward(avg, f_val[i:i + 16384], b_val[i:i + 16384])[4]
            for i in range(0, len(f_val), 16384)
        ])
        swa_val = float(np.mean(np.abs(swa_out - t_val)) * 100.0)
        sq = quantize(avg)
        sq_pred = quantized_predict(sq[0], f_val, b_val)
        sq_mae = float(np.mean(np.abs(sq_pred - np.round(t_val * 100.0))))
        sbtxt = ""
        if args.buckets > 1:
            sparts = []
            for b in range(args.buckets):
                mb = b_val == b
                if mb.any():
                    sparts.append(f"{float(np.mean(np.abs(sq_pred[mb] - np.round(t_val[mb] * 100.0)))):.1f}")
            sbtxt = f" bucket_mae {'/'.join(sparts)}cp"
        smarker = ""
        if sq_mae < best_val:
            best_val = sq_mae
            best_q = sq[0]
            best_params = avg
            smarker = " *"
            save_float_checkpoint(args.out + ".float.npz", avg,
                                  args.features, args.buckets)
        print(f"swa avg of last {swa_n} epochs: val_mae {swa_val:.1f}cp "
              f"quant_mae {sq_mae:.1f}cp{sbtxt}{smarker}", flush=True)

    if best_q is None:
        best_q = quantize(params)[0]

    export_net(args.out, best_q, args.features, args.buckets)
    size = os.path.getsize(args.out)
    clipped = quantize(best_params if best_params is not None else params)[1]
    print(f"exported {args.out} ({size / 1024:.0f} KiB), "
          f"best quantized MAE {best_val:.1f} cp, "
          f"w2 clipping {clipped * 100:.2f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
