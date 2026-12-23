#!/usr/bin/env python3
"""Generate NNUE training data: positions from Nimbus self-play games,
labelled with Stockfish scores (side-to-move perspective).

Pipeline (mirrors the recipe used by stronger engines):
- random opening plies, unbalanced openings rejected by a Stockfish check
- quiet positions only (skip in-check / almost-mated positions)
- labels at a fixed SF depth; Syzygy-exact labels for small materials
- positions whose SF best move is tactical (capture/promotion) are skipped
- games adjudicated by a sustained static-eval run or a ply cap

Output format: one line per position, "FEN4 cp result" where FEN4 is the
first four FEN fields, cp is Stockfish's score in centipawns from the side
to move (clipped to +/-1500) and result is the game result from the side to
move (1, 0.5 or 0). Older files without the result field remain readable by
the trainer.
"""

import argparse
import os
import random
import sys
import time
import zlib
from concurrent.futures import ThreadPoolExecutor

from fishtest import DEFAULT_NIMBUS, DEFAULT_SF, START_FEN, EngineError, UciEngine, score_cp

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PIECE_VALUE = {"p": 100, "n": 300, "b": 300, "r": 500, "q": 900}
TB_MEN = 5


def fen4(fen):
    return " ".join(fen.split()[:4])


def random_material_fen(rng, min_pieces=6, max_pieces=30, keep_p=0.55):
    """Random piece subset on home squares; teaches material and endgames
    that plain self-play games never reach."""
    keep_prob = {"p": keep_p, "n": keep_p, "b": keep_p, "r": keep_p,
                 "q": keep_p * 0.64}
    home = {8: "rnbqkbnr", 7: "pppppppp", 2: "PPPPPPPP", 1: "RNBQKBNR"}
    while True:
        rows = {}
        white_mat = black_mat = 0
        pieces = 0
        for rank, template in home.items():
            row = ""
            for ch in template:
                if ch.lower() == "k" or rng.random() < keep_prob[ch.lower()]:
                    row += ch
                    if ch.lower() != "k":
                        pieces += 1
                        if ch.isupper():
                            white_mat += PIECE_VALUE[ch.lower()]
                        else:
                            black_mat += PIECE_VALUE[ch.lower()]
                else:
                    row += "."
            rows[rank] = row
        if pieces < min_pieces or pieces > max_pieces or abs(white_mat - black_mat) > 400:
            continue
        ranks = []
        for r in range(8, 0, -1):
            row = rows.get(r, "")
            s, empty = "", 0
            for ch in row:
                if ch == ".":
                    empty += 1
                else:
                    if empty:
                        s += str(empty)
                        empty = 0
                    s += ch
            if empty:
                s += str(empty)
            ranks.append(s if s else "8")
        return "/".join(ranks) + f" {rng.choice('wb')} - - 0 1"


def pick_random_move(rng, status):
    moves = status["moves"]
    if not moves:
        return None
    return moves[rng.randrange(len(moves))]


def _parse_board(fen):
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
    return board


def piece_count(fen):
    return sum(1 for ch in fen.split()[0] if ch.isalpha())


def move_is_noisy(fen, move):
    """Tactical best moves (captures, promotions) make poor eval targets."""
    if not move or len(move) < 4 or move in ("0000", "(none)"):
        return False
    if len(move) > 4:
        return True  # promotion
    try:
        file_to = ord(move[2]) - ord("a")
        rank_to = int(move[3]) - 1
    except ValueError:
        return False
    if not (0 <= file_to < 8 and 0 <= rank_to < 8):
        return False
    return (rank_to * 8 + file_to) in _parse_board(fen)


def result_for(fen, result_white):
    """Game result from the side-to-move perspective."""
    return result_white if fen.split()[1] == "w" else 1.0 - result_white


def make_opening(engine, rng, plies):
    moves = []
    for _ in range(plies):
        engine.position(START_FEN, moves)
        st = engine.status()
        if not st["moves"]:
            break
        moves.append(st["moves"][rng.randrange(len(st["moves"]))])
    return moves


def opening_is_balanced(scratch, sf, moves, depth, max_cp):
    if not moves:
        return True
    scratch.position(START_FEN, moves)
    fen = scratch.status()["fen"]
    try:
        _, info = sf.analyze(fen, depth)
    except EngineError:
        return True
    if not info or "score" not in info:
        return True
    cp = score_cp(info)
    white_cp = cp if fen.split()[1] == "w" else -cp
    return abs(white_cp) <= max_cp


def play_game(nimbus_a, nimbus_b, rng, movetime, max_plies, start_fen,
              opening_moves, adjudicate_cp, adjudicate_plies, min_pieces=0):
    """Self-play one game; returns (collected FENs, result from White's view)."""
    positions = []
    for engine in (nimbus_a, nimbus_b):
        engine.ucinewgame()
    moves = list(opening_moves)
    start_ply = len(moves)
    result_white = None
    run = 0
    run_sign = 0
    last_white_cp = 0

    for ply in range(start_ply, max_plies):
        engine = nimbus_a if ply % 2 == 0 else nimbus_b
        engine.position(start_fen, moves)
        mv = engine.go_movetime(movetime)
        if not mv or mv == "0000" or mv == "(none)":
            result_white = 0.5
            break
        moves.append(mv)
        # The engine keeps its board on the pre-move position after "go", so
        # re-send the position to get post-move status/eval (side to move is
        # the opponent; mate detection and adjudication sign depend on it).
        engine.position(start_fen, moves)
        st = engine.status()

        if not st["incheck"] and st["legal"] > 1 and (
            min_pieces <= 0 or piece_count(st["fen"]) >= min_pieces):
            positions.append(fen4(st["fen"]))

        eval_cp = engine.static_eval()
        # After our move the side to move is the opponent.
        white_cp = eval_cp if ply % 2 == 1 else -eval_cp
        last_white_cp = white_cp

        if st["legal"] == 0:
            if st["incheck"]:
                result_white = 1.0 if ply % 2 == 0 else 0.0
            else:
                result_white = 0.5
            break

        halfmove = int(st["fen"].split()[4])
        if halfmove >= 100:
            result_white = 0.5
            break

        sign = 1 if white_cp > 0 else -1
        if abs(white_cp) >= adjudicate_cp and (run == 0 or sign == run_sign):
            run += 1
            run_sign = sign
        else:
            run = 0
        if run >= adjudicate_plies:
            result_white = 1.0 if sign > 0 else 0.0
            break

    if result_white is None:
        if abs(last_white_cp) >= adjudicate_cp:
            result_white = 1.0 if last_white_cp > 0 else 0.0
        else:
            result_white = 0.5
    return positions, result_white


def tb_label(tb_engine, fen):
    if tb_engine is None or piece_count(fen) > TB_MEN:
        return None
    tb_engine.position(fen, [])
    wdl = tb_engine.tb_wdl()
    if wdl == 2:
        return 1000
    if wdl == -2:
        return -1000
    if wdl == 0:
        return 0
    return None  # cursed/blessed or unavailable: fall back to SF


def label_batch(pool, entries, depth, out, tb_engine=None, tb_labels=True,
                label_nodes=0):
    results = [None] * len(entries)
    todo = []
    for i, (fen, res) in enumerate(entries):
        cp = tb_label(tb_engine, fen) if tb_labels else None
        if cp is not None:
            results[i] = (fen, cp, res)
        else:
            todo.append((i, fen, res))

    def work(eng, items):
        done = []
        for i, fen, res in items:
            try:
                if label_nodes:
                    bestmove, info = eng.analyze_nodes(fen, label_nodes)
                else:
                    bestmove, info = eng.analyze(fen, depth)
            except EngineError:
                continue
            if not info or "score" not in info:
                continue
            if bestmove and move_is_noisy(fen, bestmove):
                continue
            cp = max(-1500, min(1500, score_cp(info)))
            done.append((i, fen, cp, res))
        return done

    n_workers = min(len(pool), max(1, len(todo)))
    chunks = [todo[j::n_workers] for j in range(n_workers)]
    if n_workers > 1:
        with ThreadPoolExecutor(max_workers=n_workers) as ex:
            futs = [ex.submit(work, pool[j], chunks[j])
                    for j in range(n_workers)]
            for f in futs:
                for i, fen, cp, res in f.result():
                    results[i] = (fen, cp, res)
    else:
        for i, fen, cp, res in work(pool[0], todo):
            results[i] = (fen, cp, res)

    written = 0
    for r in results:
        if r is not None:
            fen, cp, res = r
            out.write(f"{fen} {cp} {res:g}\n")
            written += 1
    return written


def main():
    ap = argparse.ArgumentParser(description="Generate NNUE training data")
    ap.add_argument("--games", type=int, default=1600)
    ap.add_argument("--movetime", type=int, default=5, help="ms per Nimbus move")
    ap.add_argument("--max-plies", type=int, default=90)
    ap.add_argument("--random-plies", type=int, default=0,
                    help="uniformly random opening plies (book disabled when > 0)")
    ap.add_argument("--opening-attempts", type=int, default=8,
                    help="retries to find a balanced random opening")
    ap.add_argument("--opening-depth", type=int, default=8)
    ap.add_argument("--opening-max-cp", type=int, default=130,
                    help="reject openings whose SF |eval| exceeds this")
    ap.add_argument("--adjudicate-cp", type=int, default=1000)
    ap.add_argument("--adjudicate-plies", type=int, default=4)
    ap.add_argument("--no-tb", dest="tb_labels", action="store_false",
                    help="disable Syzygy-exact labels")
    ap.add_argument("--material-frac", type=float, default=0.0,
                    help="fraction of games started from random-material positions")
    ap.add_argument("--material-min-pieces", type=int, default=6,
                    help="min non-king pieces for random-material starts")
    ap.add_argument("--material-max-pieces", type=int, default=30,
                    help="max non-king pieces for random-material starts")
    ap.add_argument("--material-keep-p", type=float, default=0.55,
                    help="keep probability per random-material piece")
    ap.add_argument("--book", default=os.path.join(ROOT, "books", "nimbus_book.txt"))
    ap.add_argument("--label-depth", type=int, default=10)
    ap.add_argument("--label-nodes", type=int, default=0,
                    help="soft-node self-labels: label each position with Nimbus "
                         "search at this node count instead of Stockfish depth")
    ap.add_argument("--label-workers", type=int, default=1,
                    help="parallel Stockfish labelling processes")
    ap.add_argument("--max-seen", type=int, default=2_000_000,
                    help="cap on the in-memory duplicate-check set")
    ap.add_argument("--min-pieces", type=int, default=0,
                    help="keep only positions with at least this many total "
                         "pieces incl. kings (0 = no filter)")
    ap.add_argument("--pause-flag", default="",
                    help="pause between games while this file exists")
    ap.add_argument("--seed", type=int, default=12345)
    ap.add_argument("--output", default=os.path.join(ROOT, "data", "nnue_data.txt"))
    ap.add_argument("--append", action="store_true")
    ap.add_argument("--nimbus", default=DEFAULT_NIMBUS)
    ap.add_argument("--nnue-file", default="",
                    help="play datagen games with this NNUE net (bootstrap)")
    ap.add_argument("--stockfish", default=DEFAULT_SF)
    args = ap.parse_args()

    if not os.path.exists(args.stockfish):
        print(f"error: Stockfish not found at {args.stockfish}", file=sys.stderr)
        return 2
    if not os.path.exists(args.nimbus):
        print(f"error: Nimbus not found at {args.nimbus}", file=sys.stderr)
        return 2

    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
    rng = random.Random(args.seed)

    use_book = args.random_plies == 0
    nimbus_opts = {"Hash": 16, "OwnBook": "true" if use_book else "false",
                   "UseNNUE": "true" if args.nnue_file else "false",
                   "BookFile": os.path.abspath(args.book),
                   "BookMaxPly": 20 if use_book else 0}
    if args.nnue_file:
        nimbus_opts["EvalFile"] = os.path.abspath(args.nnue_file)
    nimbus_a = UciEngine(args.nimbus, "Nimbus (datagen A)", nimbus_opts)
    nimbus_b = UciEngine(args.nimbus, "Nimbus (datagen B)", dict(nimbus_opts))
    sf_pool = [UciEngine(args.stockfish, f"Stockfish (labeller {i + 1})",
                         {"Threads": 1, "Hash": 128})
               for i in range(max(1, args.label_workers))]
    label_pool = [nimbus_a] if args.label_nodes else sf_pool

    seen = set()
    if args.append and os.path.exists(args.output):
        with open(args.output, encoding="utf-8") as fh:
            for line in fh:
                toks = line.split()
                if len(toks) >= 5:
                    seen.add(zlib.crc32(" ".join(toks[:4]).encode()))
        print(f"resumed: {len(seen)} known positions", flush=True)
    seen_capped = False

    def is_dup(fen):
        nonlocal seen_capped
        h = zlib.crc32(fen.encode())
        if h in seen:
            return True
        if len(seen) < args.max_seen:
            seen.add(h)
        elif not seen_capped:
            seen_capped = True
            print(f"warning: duplicate set capped at {args.max_seen} entries",
                  file=sys.stderr)
        return False

    total_written = 0
    t0 = time.time()

    try:
        mode = "a" if args.append else "w"
        with open(args.output, mode, encoding="utf-8", buffering=1) as out:
            pending = []
            games_done = 0
            for g in range(args.games):
                if args.pause_flag:
                    while os.path.exists(args.pause_flag):
                        time.sleep(5)
                start_fen = START_FEN
                if args.material_frac > 0 and rng.random() < args.material_frac:
                    start_fen = random_material_fen(
                        rng, args.material_min_pieces, args.material_max_pieces,
                        args.material_keep_p)
                opening = []
                if start_fen == START_FEN and args.random_plies > 0:
                    for _ in range(args.opening_attempts):
                        opening = make_opening(nimbus_a, rng, args.random_plies)
                        if opening_is_balanced(nimbus_a, sf_pool[0], opening,
                                               args.opening_depth,
                                               args.opening_max_cp):
                            break
                    else:
                        continue
                try:
                    fens, result_white = play_game(
                        nimbus_a, nimbus_b, rng, args.movetime, args.max_plies,
                        start_fen, opening, args.adjudicate_cp,
                        args.adjudicate_plies, args.min_pieces)
                except EngineError as exc:
                    print(f"  game {g + 1} failed: {exc}", file=sys.stderr)
                    continue
                games_done += 1
                for fen in fens:
                    if is_dup(fen):
                        continue
                    pending.append((fen, result_for(fen, result_white)))

                if len(pending) >= 500:
                    total_written += label_batch(
                        label_pool, pending, args.label_depth, out,
                        nimbus_a, args.tb_labels, args.label_nodes)
                    pending = []

                if (g + 1) % 20 == 0:
                    rate = total_written / max(1e-9, time.time() - t0)
                    print(f"  {g + 1}/{args.games} games, {games_done} ok, "
                          f"{total_written} positions written ({rate:.0f}/s)",
                          flush=True)

            if pending:
                total_written += label_batch(
                    label_pool, pending, args.label_depth, out,
                    nimbus_a, args.tb_labels, args.label_nodes)
    finally:
        for engine in (nimbus_a, nimbus_b, *sf_pool):
            engine.close()

    dt = time.time() - t0
    print(f"done: {total_written} positions from {games_done} games "
          f"in {dt:.0f}s -> {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
