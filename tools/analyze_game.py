#!/usr/bin/env python3
"""Analyse a single PGN game with Stockfish and report the worst moves.

For every position on the mainline, Stockfish is queried at a fixed depth.
Evaluations are converted to White's point of view, and for the analysed
side the centipawn loss of each played move is reported.

Usage:
    python tools/analyze_game.py game.pgn --side NimbusPL --depth 16
"""

import argparse
import os
import sys

import chess
import chess.pgn

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fishtest import DEFAULT_SF, UciEngine, fmt_eval, parse_info, score_cp  # noqa: E402


def probe(engine, fen, depth, movetime):
    engine.position(fen, [])
    if movetime:
        engine.send(f"go movetime {int(movetime)}")
    else:
        engine.send(f"go depth {int(depth)}")
    best = {}

    def pred(line):
        nonlocal best
        if line.startswith("info "):
            info = parse_info(line)
            if "score" in info and info.get("pv"):
                best = info
            return False
        return line.startswith("bestmove")

    engine._wait_for(pred, max(60, depth * 3), "analysis")
    return best


def white_cp(info, board):
    cp = score_cp(info)
    return cp if board.turn == chess.WHITE else -cp


def main():
    ap = argparse.ArgumentParser(description="Per-move Stockfish analysis of one game")
    ap.add_argument("pgn")
    ap.add_argument("--side", default=None,
                    help="player name to analyse (default: White)")
    ap.add_argument("--depth", type=int, default=16)
    ap.add_argument("--movetime", type=int, default=0, help="ms per position (overrides depth)")
    ap.add_argument("--engine", default=DEFAULT_SF)
    ap.add_argument("--top", type=int, default=8)
    ap.add_argument("--trace", action="store_true", help="print the full eval trace")
    args = ap.parse_args()

    with open(args.pgn, encoding="utf-8") as fh:
        game = chess.pgn.read_game(fh)
    if game is None:
        print("error: no game in PGN", file=sys.stderr)
        return 2

    white = game.headers.get("White", "?")
    black = game.headers.get("Black", "?")
    side_name = args.side or white
    side_color = chess.WHITE if side_name.lower() == white.lower() else chess.BLACK
    if side_name.lower() not in (white.lower(), black.lower()):
        print(f"error: {side_name} not in game ({white} vs {black})", file=sys.stderr)
        return 2

    print(f"{white} vs {black} — {game.headers.get('Result', '?')} "
          f"({game.headers.get('TimeControl', '?')})")
    print(f"Analysing {side_name} moves with Stockfish depth {args.depth}"
          + (f" / {args.movetime} ms" if args.movetime else ""))

    engine = UciEngine(args.engine, "Stockfish (analysis)", {"Threads": 1, "Hash": 128})
    rows = []
    board = game.board()
    prev = None
    try:
        for move in game.mainline_moves():
            fen = board.fen()
            info = probe(engine, fen, args.depth, args.movetime)
            cp = white_cp(info, board)
            san = board.san(move)
            mover = board.turn
            rows.append({"ply": board.fullmove_number * 2 - (1 if mover == chess.WHITE else 0),
                         "move_no": board.fullmove_number, "san": san, "mover": mover,
                         "cp": cp, "best_pv": info.get("pv", [])[:1], "fen": fen})
            board.push(move)
    finally:
        engine.close()

    # Loss for each analysed-side move: best achievable (eval before) vs eval after.
    worst = []
    for i in range(len(rows) - 1):
        r, nxt = rows[i], rows[i + 1]
        if r["mover"] != side_color:
            continue
        loss = (r["cp"] - nxt["cp"]) if side_color == chess.WHITE else (nxt["cp"] - r["cp"])
        worst.append((loss, r, nxt))

    worst.sort(key=lambda t: -t[0])

    if args.trace:
        print("\nEval trace (White POV, before each move):")
        for r in rows:
            mark = "*" if r["mover"] == side_color else " "
            print(f"  {r['move_no']:>3}{'.' if r['mover'] == chess.WHITE else '...':<4}"
                  f"{r['san']:<7} {fmt_eval(r['cp']):>8}{mark}")

    print("\nWorst moves:")
    print(f"{'move':>8} {'played':>7} {'SF best':>8} {'before':>8} {'after':>8} {'loss':>7}")
    for loss, r, nxt in worst[:args.top]:
        print(f"{r['move_no']}{'.' if r['mover'] == chess.WHITE else '...':<3} "
              f"{r['san']:>7} {r['best_pv'][0] if r['best_pv'] else '?':>8} "
              f"{fmt_eval(r['cp']):>8} {fmt_eval(nxt['cp']):>8} {loss:>7}")

    # Eval trace and advantage window from the analysed side's point of view.
    peak = 0
    peak_at = None
    fell = None
    for r in rows:
        s = r["cp"] if side_color == chess.WHITE else -r["cp"]
        if s > peak:
            peak, peak_at = s, (r["move_no"], r["san"])
        if fell is None and peak >= 100 and s <= -100:
            fell = (r["move_no"], r["san"])
    print(f"\nPeak advantage: {fmt_eval(peak)} after {peak_at[0]}.{peak_at[1]}" if peak_at
          else "\nPeak advantage: none")
    if fell:
        print(f"Lost the advantage (surrendered to -1.00) at {fell[0]}.{fell[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
