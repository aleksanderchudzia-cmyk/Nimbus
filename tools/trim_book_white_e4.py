#!/usr/bin/env python3
"""Trim the Nimbus opening book to a White-side 1.e4 repertoire.

As White the book should offer exactly one first move (e2e4) plus the normal
variations of the e4 openings. As Black nothing changes: every black-to-move
entry is kept so the book still answers 1.e4, 1.d4, 1.c4, 1.Nf3, ...

Keys are normalised exactly like the engine's probe (counters stripped, ep
square dropped unless a legal en-passant capture exists), so the output file
matches OpeningBook::normalized_key.

    python tools/trim_book_white_e4.py \
        --in books/nimbus_book.txt --out books/nimbus_book_e4.txt
"""

import argparse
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
            fen = fen.strip()
            if not fen:
                continue
            moves = {}
            for tok in rest.split():
                mv, _, w = tok.partition(":")
                weight = 1
                if w:
                    try:
                        weight = int(w)
                    except ValueError:
                        pass
                moves[mv] = max(moves.get(mv, 0), max(1, weight))
            if moves:
                book[fen] = moves
    return book


def norm_key(board):
    parts = board.fen().split()
    ep = parts[3]
    if ep != "-" and not any(board.is_en_passant(m) for m in board.legal_moves):
        ep = "-"
    return " ".join([parts[0], parts[1], parts[2], ep])


def board_of(key):
    return chess.Board(key + " 0 1")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="src", default="books/nimbus_book.txt")
    ap.add_argument("--out", dest="dst", default="books/nimbus_book_e4.txt")
    ap.add_argument("--start-move", default="e2e4")
    args = ap.parse_args()

    raw = load_book(args.src)

    book = {}
    for fen, moves in raw.items():
        key = norm_key(board_of(fen))
        entry = book.setdefault(key, {})
        for mv, w in moves.items():
            entry[mv] = max(entry.get(mv, 0), w)

    start_key = norm_key(chess.Board())
    if start_key not in book or args.start_move not in book[start_key]:
        raise SystemExit(f"start position without {args.start_move} in {args.src}")
    book[start_key] = {args.start_move: book[start_key][args.start_move]}

    visited = {start_key}
    queue = deque([start_key])
    while queue:
        key = queue.popleft()
        board = board_of(key)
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
    removed_white = 0
    for key, moves in book.items():
        if key.split()[1] == "b":
            kept[key] = moves
        elif key in visited:
            kept[key] = moves
        else:
            removed_white += 1

    lines = [
        "# Nimbus opening book - White plays 1.e4 only, Black unrestricted",
        "# position (FEN without move counters) | move:weight ...",
        "",
    ]
    for fen in sorted(kept):
        items = sorted(kept[fen].items(), key=lambda kv: (-kv[1], kv[0]))
        lines.append(fen + " | " + " ".join(f"{mv}:{w}" for mv, w in items))
    with open(args.dst, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")

    print(f"input entries:  {len(book)}")
    print(f"kept entries:   {len(kept)} "
          f"(white {sum(1 for k in kept if k.split()[1] == 'w')}, "
          f"black {sum(1 for k in kept if k.split()[1] == 'b')})")
    print(f"dropped white-to-move entries: {removed_white}")
    print(f"start entry: {kept[start_key]}")
    print(f"wrote {args.dst}")


if __name__ == "__main__":
    main()
