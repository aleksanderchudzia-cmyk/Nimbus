#!/usr/bin/env python3
"""Texel-style tuning of the PeSTO eval weights against Stockfish labels.

Target: white-POV cp (label * stm sign). The feature vector (see
tools/pesto_ref.py) is linear in the eval parameters, so we solve a ridge
regression centered on the current defaults and export the result in the
text format read by src/eval.cpp (`EvalParams`).

Usage:
  python tools/pesto_tune.py --data data/nnue_d10.txt --out params/eval_full.txt
  python tools/pesto_tune.py --scalars-only --out params/eval_scalars.txt
"""

import argparse
import multiprocessing as mp
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pesto_ref as P  # noqa: E402

_LAYOUT = P.feature_layout()
MG_MASK = np.zeros(P.DIM, bool)
EG_MASK = np.zeros(P.DIM, bool)
PST_MASK = np.zeros(P.DIM, bool)
_off = 0
for _name, _size in _LAYOUT:
    if _name.endswith("_mg"):
        MG_MASK[_off:_off + _size] = True
    elif _name.endswith("_eg"):
        EG_MASK[_off:_off + _size] = True
    if _name.startswith("pst_"):
        PST_MASK[_off:_off + _size] = True
    _off += _size


def _extract_chunk(lines):
    n = len(lines)
    feats = np.zeros((n, P.DIM), np.float32)
    phase = np.zeros(n, np.float32)
    y = np.zeros(n, np.float32)
    for i, line in enumerate(lines):
        fen, cp = line
        x, ph = P.features(fen)
        feats[i] = x
        phase[i] = ph
        y[i] = int(cp) * x[P._OFFSET["tempo"]]
    return feats, phase, y


def load_data(path, max_positions, seed, drop_clipped, workers):
    lines = []
    dropped = 0
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            fen, cp = line.rsplit(" ", 1)
            if drop_clipped and abs(int(cp)) >= 1500:
                dropped += 1
                continue
            lines.append((fen, cp))
    if max_positions and len(lines) > max_positions:
        rng = np.random.default_rng(seed)
        idx = rng.choice(len(lines), max_positions, replace=False)
        lines = [lines[i] for i in sorted(idx)]
    print(f"data: {len(lines)} positions (dropped clipped: {dropped})", flush=True)

    t0 = time.time()
    chunks = [lines[i:i + 4000] for i in range(0, len(lines), 4000)]
    if workers > 1:
        with mp.Pool(workers) as pool:
            parts = pool.map(_extract_chunk, chunks)
    else:
        parts = [_extract_chunk(c) for c in chunks]
    feats = np.concatenate([p[0] for p in parts])
    phase = np.concatenate([p[1] for p in parts])
    y = np.concatenate([p[2] for p in parts])
    print(f"features: {feats.shape} in {time.time() - t0:.1f}s", flush=True)
    return feats, phase, y


def design_rows(feats, phase):
    x = feats.copy()
    x[:, MG_MASK] *= (phase / 24.0)[:, None]
    x[:, EG_MASK] *= ((24.0 - phase) / 24.0)[:, None]
    return x


def fit(feats, phase, y, train_idx, val_idx, lams, scalars_only, ridge):
    beta0 = np.array(P.default_vector(), np.float64)
    n = feats.shape[0]
    dim = P.DIM
    A = np.zeros((dim, dim))
    b = np.zeros(dim)
    val_x = design_rows(feats[val_idx], phase[val_idx])
    val_y = y[val_idx]
    default_val_mae = float(np.mean(np.abs(val_x @ beta0 - val_y)))

    chunk = 4096
    for start in range(0, len(train_idx), chunk):
        idx = train_idx[start:start + chunk]
        x = design_rows(feats[idx], phase[idx])
        yc = y[idx]
        A += x.T @ x
        b += x.T @ (yc - x @ beta0)
    print(f"normal equations done, dim {dim}; default val MAE {default_val_mae:.1f} cp",
          flush=True)

    d = np.sqrt(np.maximum(np.diag(A), 1e-9))
    active = np.ones(dim, bool)
    if scalars_only:
        active = ~PST_MASK
    act = np.flatnonzero(active)
    Aa = A[np.ix_(act, act)]
    ba = b[act]
    da = d[act]

    results = []
    for lam in lams:
        delta = np.zeros(dim)
        if ridge == "uniform":
            reg = lam * np.eye(len(act))
        else:
            reg = lam * np.diag(da * da)
        try:
            delta[act] = np.linalg.solve(Aa + reg, ba)
        except np.linalg.LinAlgError:
            continue
        beta = beta0 + delta
        pred = val_x @ beta
        mae = float(np.mean(np.abs(pred - val_y)))
        corr = float(np.corrcoef(pred, val_y)[0, 1])
        bal = np.abs(val_y) <= 150
        mae_bal = float(np.mean(np.abs(pred[bal] - val_y[bal]))) if bal.any() else 0.0
        results.append((mae, lam, corr, mae_bal, beta.copy()))
        print(f"  lambda {lam:8.3g}: val MAE {mae:6.1f}  corr {corr:.4f}  "
              f"MAE(|cp|<=150) {mae_bal:5.1f}", flush=True)
    results.sort(key=lambda r: r[0])
    return beta0, default_val_mae, results[0]


def export_params(path, beta):
    beta = np.rint(beta).astype(np.int64)
    off = P._OFFSET
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    names = ["pawn", "knight", "bishop", "rook", "queen", "king"]
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("# Nimbus PeSTO tuned eval parameters\n")
        fh.write("mat_mg " + " ".join(map(str, beta[off["mat_mg"]:off["mat_mg"] + 6])) + "\n")
        fh.write("mat_eg " + " ".join(map(str, beta[off["mat_eg"]:off["mat_eg"] + 6])) + "\n")
        for pt, name in enumerate(names):
            mg = beta[off["pst_mg"] + pt * 64: off["pst_mg"] + (pt + 1) * 64]
            eg = beta[off["pst_eg"] + pt * 64: off["pst_eg"] + (pt + 1) * 64]
            fh.write(f"pst_mg_{name} " + " ".join(map(str, mg)) + "\n")
            fh.write(f"pst_eg_{name} " + " ".join(map(str, eg)) + "\n")
        fh.write(f"bishop_pair_mg {beta[off['bishop_pair_mg']]}\n")
        fh.write(f"bishop_pair_eg {beta[off['bishop_pair_eg']]}\n")
        fh.write("passed_mg " + " ".join(map(str, beta[off["passed_mg"]:off["passed_mg"] + 8])) + "\n")
        fh.write("passed_eg " + " ".join(map(str, beta[off["passed_eg"]:off["passed_eg"] + 8])) + "\n")
        fh.write("mob_mg " + " ".join(map(str, beta[off["mob_mg"]:off["mob_mg"] + 4])) + "\n")
        fh.write("mob_eg " + " ".join(map(str, beta[off["mob_eg"]:off["mob_eg"] + 4])) + "\n")
        fh.write(f"doubled_mg {beta[off['doubled_mg']]}\n")
        fh.write(f"doubled_eg {beta[off['doubled_eg']]}\n")
        fh.write(f"isolated_mg {beta[off['isolated_mg']]}\n")
        fh.write(f"isolated_eg {beta[off['isolated_eg']]}\n")
        fh.write(f"rook_semi_mg {beta[off['rook_semi_mg']]}\n")
        fh.write(f"rook_semi_eg {beta[off['rook_semi_eg']]}\n")
        fh.write(f"rook_open_mg {beta[off['rook_open_mg']]}\n")
        fh.write(f"rook_open_eg {beta[off['rook_open_eg']]}\n")
        fh.write(f"shield_pawns_mg {beta[off['shield_pawns_mg']]}\n")
        fh.write(f"shield_pawns_eg {beta[off['shield_pawns_eg']]}\n")
        fh.write(f"shield_active_mg {beta[off['shield_active_mg']]}\n")
        fh.write(f"shield_active_eg {beta[off['shield_active_eg']]}\n")
        fh.write(f"threat_pawn_mg {beta[off['threat_pawn_mg']]}\n")
        fh.write(f"threat_pawn_eg {beta[off['threat_pawn_eg']]}\n")
        fh.write(f"threat_minor_mg {beta[off['threat_minor_mg']]}\n")
        fh.write(f"threat_minor_eg {beta[off['threat_minor_eg']]}\n")
        fh.write("king_danger_mg " + " ".join(map(str, beta[off["king_danger_mg"]:off["king_danger_mg"] + 16])) + "\n")
        fh.write("king_danger_eg " + " ".join(map(str, beta[off["king_danger_eg"]:off["king_danger_eg"] + 16])) + "\n")
        fh.write(f"passed_king_eg {beta[off['passed_king_eg']]}\n")
        fh.write(f"connected_passer_eg {beta[off['connected_passer_eg']]}\n")
        fh.write(f"rook_behind_passer_eg {beta[off['rook_behind_passer_eg']]}\n")
        fh.write(f"outpost_mg {beta[off['outpost_mg']]}\n")
        fh.write(f"outpost_eg {beta[off['outpost_eg']]}\n")
        fh.write(f"backward_mg {beta[off['backward_mg']]}\n")
        fh.write(f"backward_eg {beta[off['backward_eg']]}\n")
        fh.write(f"island_mg {beta[off['island_mg']]}\n")
        fh.write(f"island_eg {beta[off['island_eg']]}\n")
        fh.write(f"storm_mg {beta[off['storm_mg']]}\n")
        fh.write(f"storm_eg {beta[off['storm_eg']]}\n")
        fh.write(f"tempo {beta[off['tempo']]}\n")
    print(f"exported {path}")


def main():
    ap = argparse.ArgumentParser(description="Tune PeSTO eval weights")
    ap.add_argument("--data", default=os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "data", "nnue_d10.txt"))
    ap.add_argument("--out", default="params/eval_tuned.txt")
    ap.add_argument("--max-positions", type=int, default=0)
    ap.add_argument("--val-frac", type=float, default=0.1)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--keep-clipped", action="store_true")
    ap.add_argument("--scalars-only", action="store_true",
                    help="keep PST tables at their defaults")
    ap.add_argument("--workers", type=int, default=max(1, min(8, os.cpu_count() or 4)))
    ap.add_argument("--lams", default="1e-4,3e-4,1e-3,3e-3,1e-2,3e-2,1e-1")
    ap.add_argument("--ridge", choices=("scaled", "uniform"), default="scaled")
    args = ap.parse_args()

    feats, phase, y = load_data(args.data, args.max_positions, args.seed,
                                not args.keep_clipped, args.workers)
    n = feats.shape[0]
    rng = np.random.default_rng(args.seed)
    perm = rng.permutation(n)
    n_val = max(1, int(n * args.val_frac))
    val_idx, train_idx = perm[:n_val], perm[n_val:]
    lams = [float(v) for v in args.lams.split(",")]

    beta0, default_mae, (best_mae, best_lam, corr, mae_bal, beta) = fit(
        feats, phase, y, train_idx, val_idx, lams, args.scalars_only, args.ridge)

    print(f"\nbest: lambda {best_lam:g} -> val MAE {best_mae:.1f} cp "
          f"(default {default_mae:.1f}), corr {corr:.4f}, "
          f"MAE(|cp|<=150) {mae_bal:.1f}")
    delta = beta - beta0
    print(f"max |delta PST| {np.abs(delta[PST_MASK]).max():.1f}, "
          f"max |delta scalar| {np.abs(delta[~PST_MASK]).max():.1f}")
    export_params(args.out, beta)
    return 0


if __name__ == "__main__":
    sys.exit(main())