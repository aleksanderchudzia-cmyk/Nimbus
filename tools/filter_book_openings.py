#!/usr/bin/env python3
"""Rewrite book entries that steer White into loss-heavy opening systems.

At the targeted positions the current book move (e.g. 3.Bb5 entering the
Ruy Lopez Morphy / Rossolimo, or 3.d4 vs 2...d6) is replaced with the
highest-ranked Stockfish MultiPV move that is not blocked. Weights are kept.
A backup of the original book is written next to it.

    python tools/filter_book_openings.py \
        --book books/nimbus_book.txt
"""

import argparse
import os
import shutil
import sys

import chess

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fishtest import DEFAULT_SF, UciEngine, parse_info  # noqa: E402

BLOCKED = {
    # move history (uci) -> moves to avoid at the resulting position
    "e2e4 e7e5 g1f3 b8c6": {"f1b5"},   # Ruy Lopez (Morphy lines)
    "e2e4 c7c5 g1f3 b8c6": {"f1b5"},   # Rossolimo
    "e2e4 c7c5 g1f3 d7d6": {"d2d4"},   # Open Sicilian (Modern etc.)
}


def norm_key(board):
    parts = board.fen().split()
    ep = parts[3]
    if ep != "-" and not any(board.is_en_passant(m) for m in board.legal_moves):
        ep = "-"
    return " ".join([parts[0], parts[1], parts[2], ep])


def load_book(path):
    book = {}
    with open(path, encoding="utf-8") as fh:
        for raw in fh:
            line = raw.split("#", 1)[0].strip()
            if not line or "|" not in line:
                continue
            fen, rest = line.split("|", 1)
            moves = {}
            for tok in rest.split():
                mv, _, w = tok.partition(":")
                try:
                    weight = int(w)
                except ValueError:
                    weight = 1
                moves[mv] = max(moves.get(mv, 0), max(1, weight))
            if moves:
                book[fen.strip()] = moves
    return book


def dump_book(path, book):
    lines = [
        "# Nimbus opening book - White: 1.e4, filtered against loss-heavy systems",
        "# position (FEN without move counters) | move:weight ...",
        "",
    ]
    for fen in sorted(book):
        items = sorted(book[fen].items(), key=lambda kv: (-kv[1], kv[0]))
        lines.append(fen + " | " + " ".join(f"{mv}:{w}" for mv, w in items))
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")


def sf_alternatives(sf, board, depth, multipv):
    sf.ucinewgame()
    sf.setoption("MultiPV", multipv)
    sf.position(board.fen(), [])
    pvs = {}

    def pred(line):
        if line.startswith("info "):
            info = parse_info(line)
            if "pv" in info and "multipv" in info:
                pv = info["pv"]
                pvs.setdefault(int(info["multipv"]), pv[0] if isinstance(pv, list) else pv.split()[0])
            return False
        return line.startswith("bestmove")

    sf.send(f"go depth {depth}")
    sf._wait_for(pred, 180, "multipv analysis")
    sf.setoption("MultiPV", 1)
    return [pvs[k] for k in sorted(pvs)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--book", default="books/nimbus_book.txt")
    ap.add_argument("--stockfish", default=DEFAULT_SF)
    ap.add_argument("--depth", type=int, default=16)
    ap.add_argument("--multipv", type=int, default=6)
    args = ap.parse_args()

    book = load_book(args.book)
    changes = []
    sf = UciEngine(args.stockfish, "Stockfish (book filter)")
    try:
        for hkey, blocked in BLOCKED.items():
            board = chess.Board()
            for uci in hkey.split():
                m = chess.Move.from_uci(uci)
                if m not in board.legal_moves:
                    print(f"{hkey}: illegal history, skipped")
                    break
                board.push(m)
            else:
                key = norm_key(board)
                entry = book.get(key)
                if not entry:
                    print(f"{hkey}: position not in book, skipped")
                    continue
                hit = [mv for mv in entry if mv in blocked]
                if not hit:
                    print(f"{hkey}: no blocked move in book ({list(entry)}), ok")
                    continue
                alts = sf_alternatives(sf, board, args.depth, args.multipv)
                repl = None
                for mv in alts:
                    if mv in blocked:
                        continue
                    try:
                        m = chess.Move.from_uci(mv)
                    except ValueError:
                        continue
                    if m in board.legal_moves:
                        repl = mv
                        break
                if repl is None:
                    print(f"{hkey}: no replacement found, leaving {hit}")
                    continue
                weight = max(entry[mv] for mv in hit)
                for mv in hit:
                    entry.pop(mv, None)
                entry[repl] = weight
                changes.append((hkey, hit, repl, weight, alts))
    finally:
        sf.close()

    if not changes:
        print("no changes")
        return 0

    backup = args.book + ".pre_filter.bak"
    shutil.copyfile(args.book, backup)
    dump_book(args.book, book)
    print(f"backup: {backup}")
    for hkey, hit, repl, w, alts in changes:
        print(f"{hkey}: {hit} -> {repl} (w={w})  alt order: {alts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
