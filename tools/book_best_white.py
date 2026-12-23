#!/usr/bin/env python3
"""Collapse the e4 book to one (best) white move per position.

White-to-move entries inside the 1.e4 subtree keep only the highest-weight
move (the generator's Stockfish ranking). Weight ties are resolved by a
Stockfish MultiPV probe at --depth. Black-to-move entries stay untouched.

    python tools/book_best_white.py --in books/nimbus_book_e4.txt \
        --out books/nimbus_book_e4best.txt --stockfish <sf.exe>
"""

import argparse
import subprocess
from collections import deque

import chess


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


def norm_key(board):
    parts = board.fen().split()
    ep = parts[3]
    if ep != "-" and not any(board.is_en_passant(m) for m in board.legal_moves):
        ep = "-"
    return " ".join([parts[0], parts[1], parts[2], ep])


def sf_best(path, fen, moves, depth):
    eng = subprocess.Popen(
        [path], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        text=True, bufsize=1)
    eng.stdin.write("uci\n")
    eng.stdin.write(f"setoption name MultiPV value {len(moves)}\n")
    eng.stdin.write("setoption name Threads value 1\n")
    eng.stdin.write("setoption name Hash value 64\n")
    eng.stdin.write(f"position fen {fen} 0 1\n")
    eng.stdin.write(f"go depth {depth}\n")
    eng.stdin.flush()
    scores = {}
    while True:
        line = eng.stdout.readline()
        if not line:
            break
        if line.startswith("bestmove"):
            break
        if line.startswith("info ") and " pv " in line and " multipv " in line:
            parts = line.split()
            mpv = int(parts[parts.index("multipv") + 1])
            cp = None
            for i, tok in enumerate(parts):
                if tok == "score":
                    kind = parts[i + 1]
                    val = int(parts[i + 2])
                    if kind == "cp":
                        cp = val
                    elif kind == "mate":
                        cp = 100000 - abs(val)
            pv = parts[parts.index("pv") + 1]
            if cp is not None:
                scores[pv] = cp
    eng.stdin.write("quit\n")
    eng.wait()
    return scores


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="src", default="books/nimbus_book_e4.txt")
    ap.add_argument("--out", dest="dst", default="books/nimbus_book_e4best.txt")
    ap.add_argument("--stockfish", default=r"C:\Users\Komputer\Downloads"
                    r"\stockfish\stockfish-windows-x86-64-universal.exe")
    ap.add_argument("--depth", type=int, default=24)
    ap.add_argument("--prefer", action="append", default=[],
                    metavar="FENPREFIX=MOVE",
                    help="force a move for white entries starting with FENPREFIX")
    args = ap.parse_args()
    prefs = []
    for spec in args.prefer:
        prefix, _, mv = spec.partition("=")
        prefs.append((prefix.strip(), mv.strip()))

    init = load_book(args.src)
    book = {}
    for fen, moves in init.items():
        key = norm_key(chess.Board(fen + " 0 1"))
        entry = book.setdefault(key, {})
        for mv, w in moves.items():
            entry[mv] = max(entry.get(mv, 0), w)

    start_key = norm_key(chess.Board())
    resolved = []
    for key in [k for k in book if k.split()[1] == "w"]:
        moves = book[key]
        top = max(moves.values())
        tied = [mv for mv, w in moves.items() if w == top]
        if len(tied) > 1:
            fen = key + " 0 1"
            scores = sf_best(args.stockfish, fen, tied, args.depth)
            best = max(tied, key=lambda m: (scores.get(m, -10**9), m))
            resolved.append((key, tied, best,
                             {m: scores.get(m) for m in tied}))
            book[key] = {best: top}
        else:
            book[key] = {tied[0]: top}

    for prefix, mv in prefs:
        hits = [k for k in book
                if k.split()[1] == "w" and k.startswith(prefix)]
        if not hits:
            raise SystemExit(f"--prefer: no white entry matches {prefix!r}")
        wanted = chess.Move.from_uci(mv)
        for k in hits:
            match = next((u for u in book[k]
                          if chess.Move.from_uci(u) == wanted), None)
            book[k] = {match: book[k][match]} if match else {mv: 24}
            resolved.append((k, ["preferred"], mv, {}))

    visited = {start_key}
    queue = deque([start_key])
    while queue:
        key = queue.popleft()
        board = chess.Board(key + " 0 1")
        for uci in book.get(key, {}):
            try:
                mv = chess.Move.from_uci(uci)
            except ValueError:
                continue
            if mv not in board.legal_moves:
                continue
            nxt = board.copy()
            nxt.push(mv)
            k2 = norm_key(nxt)
            if k2 in book and k2 not in visited:
                visited.add(k2)
                queue.append(k2)

    kept = {}
    dropped = 0
    for key, moves in book.items():
        if key.split()[1] == "b" or key in visited:
            kept[key] = moves
        else:
            dropped += 1

    lines = [
        "# Nimbus opening book - White: 1.e4 and the single best move after it",
        "# position (FEN without move counters) | move:weight ...",
        "",
    ]
    for fen in sorted(kept):
        items = sorted(kept[fen].items(), key=lambda kv: (-kv[1], kv[0]))
        lines.append(fen + " | " + " ".join(f"{mv}:{w}" for mv, w in items))
    with open(args.dst, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")

    print(f"entries in: {len(book)}, kept: {len(kept)} "
          f"(white {sum(1 for k in kept if k.split()[1] == 'w')}, "
          f"black {sum(1 for k in kept if k.split()[1] == 'b')})")
    print(f"unreachable white entries dropped: {dropped}")
    print(f"ties resolved by Stockfish depth {args.depth}: {len(resolved)}")
    for key, tied, best, scores in resolved:
        print(f"  {key.split()[0]:45s} {tied} -> {best} {scores}")
    print(f"wrote {args.dst}")


if __name__ == "__main__":
    main()
