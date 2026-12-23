#!/usr/bin/env python3
"""Build a Nimbus opening book from Stockfish's analysis.

Walks the opening tree breadth-first. At every position Stockfish returns
MultiPV lines; moves within --max-gap centipawns of the best move are stored
in the book with a weight derived from their evaluation gap, and the children
are expanded further. The result is a text book understood by Nimbus
(OwnBook / BookFile options):

    <fen> | e2e4:24 d2d4:18 g1f3:12

Examples:
    python tools/make_book.py
    python tools/make_book.py --depth 16 --max-plies 12 --max-nodes 200
    python tools/make_book.py --out books/nimbus_book.txt --multipv 4

Existing books are merged, so the book can grow over repeated runs.
Only the Python standard library is required.
"""

import argparse
import os
import sys
from collections import deque

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fishtest import (  # noqa: E402
    DEFAULT_NIMBUS,
    DEFAULT_SF,
    START_FEN,
    UciEngine,
    parse_info,
    score_cp,
)


def normalize_fen(fen):
    return " ".join(fen.split()[:4])


def load_book(path):
    book = {}
    if not os.path.exists(path):
        return book
    with open(path, encoding="utf-8") as fh:
        for raw in fh:
            line = raw.split("#", 1)[0].strip()
            if not line or "|" not in line:
                continue
            fen, rest = line.split("|", 1)
            fen = fen.strip()
            moves = {}
            for tok in rest.split():
                if ":" in tok:
                    mv, w = tok.split(":", 1)
                    try:
                        weight = int(w)
                    except ValueError:
                        continue
                else:
                    mv, weight = tok, 1
                moves[mv] = max(moves.get(mv, 0), max(1, weight))
            if moves:
                book[fen] = moves
    return book


def save_book(path, book):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    lines = [
        "# Nimbus opening book",
        "# position (FEN without move counters) | move:weight ...",
        "",
    ]
    for fen in sorted(book):
        items = sorted(book[fen].items(), key=lambda kv: (-kv[1], kv[0]))
        lines.append(fen + " | " + " ".join(f"{mv}:{w}" for mv, w in items))
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


class MultiPvEngine(UciEngine):
    def analyse_multipv(self, fen, depth, multipv, movetime=None):
        self.setoption("MultiPV", multipv)
        self.position(fen, [])
        if movetime:
            self.send(f"go movetime {int(movetime)}")
            timeout = movetime / 1000.0 + 60
        else:
            self.send(f"go depth {int(depth)}")
            timeout = max(60, depth * 3)

        by_rank = {}

        def pred(line):
            if line.startswith("info "):
                info = parse_info(line)
                if ("score" in info and "multipv" in info and "pv" in info
                        and info["pv"]):
                    by_rank[info["multipv"]] = info
                return False
            if line.startswith("bestmove"):
                return True
            return False

        self._wait_for(pred, timeout, f"multipv analysis at depth {depth}")
        return [by_rank[k] for k in sorted(by_rank)]


class Referee:
    def __init__(self, path):
        self.engine = UciEngine(path, "Nimbus (referee)", {"Hash": 16})

    def position(self, moves):
        self.engine.position(START_FEN, list(moves))
        return self.engine.status()

    def close(self):
        self.engine.close()


def build(sf, referee, book, args):
    queue = deque([()])
    visited = set()
    nodes = 0
    entries_added = 0

    while queue and nodes < args.max_nodes:
        line = queue.popleft()
        status = referee.position(line)
        key = normalize_fen(status["fen"])
        if key in visited:
            continue
        visited.add(key)

        if status["legal"] == 0:
            continue
        if args.skip_known and key in book:
            if len(line) < args.max_plies:
                for move in book[key]:
                    queue.append(line + (move,))
            continue

        is_root = not line
        white_to_move = status["fen"].split()[1] == "w"
        mp = args.multipv
        gapmax = args.max_gap
        if is_root:
            if args.root_multipv > 0:
                mp = args.root_multipv
            if args.root_max_gap >= 0:
                gapmax = args.root_max_gap
        elif white_to_move:
            if args.white_multipv > 0:
                mp = args.white_multipv
            if args.white_max_gap >= 0:
                gapmax = args.white_max_gap
        else:
            if args.black_multipv > 0:
                mp = args.black_multipv
            if args.black_max_gap >= 0:
                gapmax = args.black_max_gap
        if len(line) == 1:
            if args.first_reply_multipv > 0:
                mp = args.first_reply_multipv
            if args.first_reply_max_gap >= 0:
                gapmax = args.first_reply_max_gap
        infos = sf.analyse_multipv(status["fen"], args.depth, mp,
                                   args.analyse_movetime or None)
        if not infos:
            continue

        nodes += 1
        best_cp = score_cp(infos[0])
        if abs(best_cp) > args.max_eval:
            continue

        accepted = []
        for info in infos:
            gap = max(0, best_cp - score_cp(info))
            if gap > gapmax:
                continue
            move = info["pv"][0]
            weight = max(1, args.weight_base - gap)
            accepted.append((move, weight))

        if is_root and args.root_moves:
            keep = set(args.root_moves.split(","))
            accepted = [(m, w) for m, w in accepted if m in keep]
        if is_root and args.exclude_root_moves:
            drop = set(args.exclude_root_moves.split(","))
            accepted = [(m, w) for m, w in accepted if m not in drop]
        if len(line) == 1 and args.first_reply_moves:
            keep = set(args.first_reply_moves.split(","))
            accepted = [(m, w) for m, w in accepted if m in keep]

        if not accepted:
            continue

        if not (is_root and args.no_root_entry):
            entry = book.setdefault(key, {})
            for move, weight in accepted:
                if move not in entry:
                    entries_added += 1
                entry[move] = max(entry.get(move, 0), weight)

        if len(line) < args.max_plies:
            for move, _ in accepted:
                queue.append(line + (move,))

        if nodes % 10 == 0 or nodes == args.max_nodes:
            print(f"  {nodes} positions, {entries_added} moves, "
                  f"{len(queue)} in queue", flush=True)
        if args.save_every and nodes % args.save_every == 0:
            save_book(args.out, book)
            print(f"  checkpoint saved at {nodes} positions", flush=True)

    return nodes, entries_added


def main():
    ap = argparse.ArgumentParser(description="Learn a Nimbus opening book from Stockfish")
    ap.add_argument("--out", default=os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "books", "nimbus_book.txt"))
    ap.add_argument("--depth", type=int, default=14)
    ap.add_argument("--analyse-movetime", type=int, default=0,
                    help="ms per position (overrides --depth)")
    ap.add_argument("--max-plies", type=int, default=10,
                    help="book covers positions up to this ply")
    ap.add_argument("--multipv", type=int, default=3)
    ap.add_argument("--max-gap", type=int, default=25,
                    help="max centipawn gap to the best move for inclusion")
    ap.add_argument("--max-eval", type=int, default=150,
                    help="skip positions already decided by more than this")
    ap.add_argument("--weight-base", type=int, default=24)
    ap.add_argument("--max-nodes", type=int, default=100)
    ap.add_argument("--save-every", type=int, default=100,
                    help="checkpoint the book file every N positions (0 = only at end)")
    ap.add_argument("--skip-known", action="store_true",
                    help="do not re-analyse positions already in the book")
    ap.add_argument("--no-merge", action="store_true",
                    help="start from an empty book instead of merging")
    ap.add_argument("--stockfish", default=DEFAULT_SF)
    ap.add_argument("--nimbus", default=DEFAULT_NIMBUS)
    ap.add_argument("--white-multipv", type=int, default=0,
                    help="MultiPV override for White-to-move positions (0 = --multipv)")
    ap.add_argument("--black-multipv", type=int, default=0,
                    help="MultiPV override for Black-to-move positions (0 = --multipv)")
    ap.add_argument("--white-max-gap", type=int, default=-1,
                    help="max centipawn gap override for White-to-move positions")
    ap.add_argument("--black-max-gap", type=int, default=-1,
                    help="max centipawn gap override for Black-to-move positions")
    ap.add_argument("--root-multipv", type=int, default=0,
                    help="MultiPV override at the start position")
    ap.add_argument("--root-max-gap", type=int, default=-1,
                    help="max centipawn gap override at the start position")
    ap.add_argument("--root-moves", default="",
                    help="comma-separated UCI moves kept at the start position")
    ap.add_argument("--exclude-root-moves", default="",
                    help="comma-separated UCI moves dropped at the start position")
    ap.add_argument("--no-root-entry", action="store_true",
                    help="do not store an entry for the start position, only expand its moves")
    ap.add_argument("--first-reply-multipv", type=int, default=0,
                    help="MultiPV override for the opponent's first reply (ply 1)")
    ap.add_argument("--first-reply-max-gap", type=int, default=-1,
                    help="max centipawn gap override for the opponent's first reply (ply 1)")
    ap.add_argument("--first-reply-moves", default="",
                    help="comma-separated UCI moves kept at the opponent's first reply (ply 1)")
    args = ap.parse_args()

    if not os.path.exists(args.stockfish):
        print(f"error: Stockfish not found at {args.stockfish}", file=sys.stderr)
        return 2

    book = {} if args.no_merge else load_book(args.out)
    before = sum(len(m) for m in book.values())

    sf = MultiPvEngine(args.stockfish, "Stockfish (book)",
                       {"Threads": 1, "Hash": 128})
    referee = Referee(args.nimbus)
    try:
        print(f"Building book to {args.out} "
              f"(depth {args.depth}, up to {args.max_plies} plies, "
              f"multipv {args.multipv}, max {args.max_nodes} positions)")
        nodes, added = build(sf, referee, book, args)
        save_book(args.out, book)
    finally:
        sf.close()
        referee.close()

    total = sum(len(m) for m in book.values())
    print(f"Done: {nodes} positions analysed, {len(book)} positions in book, "
          f"{total} moves ({added} new, {before} before)")
    print(f"Book written to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
