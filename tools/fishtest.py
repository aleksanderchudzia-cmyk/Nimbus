#!/usr/bin/env python3
"""Fishtest-style harness for Nimbus.

Plays Nimbus against itself or against Stockfish, saves PGN, then uses
Stockfish to analyse every Nimbus move and reports where it went wrong
(centipawn loss, Stockfish's preferred move, principal variation).

Examples:
    python tools/fishtest.py --games 2 --mode self --movetime 100
    python tools/fishtest.py --games 2 --mode stockfish --sf-skill 3
    python tools/fishtest.py --games 4 --movetime 200 --analyze-depth 14 --no-analysis

Only the Python standard library is required.
"""

import argparse
import json
import math
import os
import queue
import random
import subprocess
import sys
import threading
import time
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_NIMBUS = os.path.join(ROOT, "build", "nimbus.exe")
DEFAULT_SF = r"C:\Users\Komputer\Downloads\stockfish\stockfish-windows-x86-64-universal.exe"

START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"


class EngineError(RuntimeError):
    pass


class _Tee:
    def __init__(self, *streams):
        self.streams = streams

    def write(self, s):
        for st in self.streams:
            st.write(s)
        return len(s)

    def flush(self):
        for st in self.streams:
            st.flush()


def parse_info(line):
    toks = line.split()
    out = {}
    i = 0
    while i < len(toks) - 1:
        t = toks[i]
        try:
            if t == "depth":
                out["depth"] = int(toks[i + 1])
            elif t == "seldepth":
                out["seldepth"] = int(toks[i + 1])
            elif t == "score" and i + 2 < len(toks):
                out["score_type"] = toks[i + 1]
                out["score"] = int(toks[i + 2])
            elif t == "multipv":
                out["multipv"] = int(toks[i + 1])
            elif t == "nodes":
                out["nodes"] = int(toks[i + 1])
            elif t == "nps":
                out["nps"] = int(toks[i + 1])
            elif t == "pv":
                out["pv"] = toks[i + 1:]
                break
        except ValueError:
            pass
        i += 1
    return out


def score_cp(info):
    """Score from the side-to-move perspective, scaled to centipawns.

    Mate scores are mapped to +/-10000 so that eval differences stay
    meaningful for centipawn-loss statistics.
    """
    kind = info.get("score_type")
    val = info.get("score", 0)
    if kind == "cp":
        return val
    if kind == "mate":
        return 10000 - val * 10 if val > 0 else -10000 - (-val) * 10
    return 0


def fmt_eval(cp):
    if cp >= 9000:
        n = max(1, round((10000 - cp) / 10))
        return f"#{n}"
    if cp <= -9000:
        n = max(1, round((10000 + cp) / 10))
        return f"#-{n}"
    return f"{cp / 100:+.2f}"


class UciEngine:
    def __init__(self, path, name, options=None, startup_timeout=60.0):
        if not os.path.exists(path):
            raise EngineError(f"engine binary not found: {path}")
        self.name = name
        self.proc = subprocess.Popen(
            [path],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        self.lines = queue.Queue()
        self.reader = threading.Thread(target=self._read_stdout, daemon=True)
        self.reader.start()

        self.send("uci")
        self._wait_for(lambda l: l == "uciok", startup_timeout, "uciok")
        for key, value in (options or {}).items():
            self.setoption(key, value)
        self.send("isready")
        self._wait_for(lambda l: l == "readyok", startup_timeout, "readyok")

    def _read_stdout(self):
        try:
            for line in self.proc.stdout:
                self.lines.put(line.rstrip("\r\n"))
        finally:
            self.lines.put(None)

    def send(self, cmd):
        if self.proc.poll() is not None:
            raise EngineError(f"{self.name} process has exited")
        self.proc.stdin.write(cmd + "\n")
        self.proc.stdin.flush()

    def _wait_for(self, predicate, timeout, what):
        deadline = time.monotonic() + timeout
        recent = []
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                tail = " | ".join(recent[-3:])
                raise EngineError(f"{self.name}: timeout waiting for {what} (last: {tail})")
            try:
                line = self.lines.get(timeout=min(remaining, 1.0))
            except queue.Empty:
                continue
            if line is None:
                raise EngineError(f"{self.name} exited while waiting for {what}")
            recent.append(line)
            if len(recent) > 20:
                recent.pop(0)
            result = predicate(line)
            if result:
                return result

    def setoption(self, name, value=None):
        cmd = f"setoption name {name}"
        if value is not None:
            cmd += f" value {value}"
        self.send(cmd)

    def ucinewgame(self):
        self.send("ucinewgame")
        self.send("isready")
        self._wait_for(lambda l: l == "readyok", 30, "readyok")

    def position(self, fen, moves):
        cmd = "position startpos" if fen == START_FEN else f"position fen {fen}"
        if moves:
            cmd += " moves " + " ".join(moves)
        self.send(cmd)

    def status(self):
        self.send("status")

        def pred(line):
            if not line.startswith("status "):
                return False
            parts = line.split()
            return {
                "fen": " ".join(parts[2:8]),
                "legal": int(parts[9]),
                "incheck": int(parts[11]),
                "moves": parts[13:] if len(parts) > 12 else [],
            }

        return self._wait_for(pred, 30, "status")

    def san(self, uci_move):
        self.send(f"san {uci_move}")
        line = self._wait_for(lambda l: l if l.startswith("san ") else None, 30,
                              f"san {uci_move}")
        return line[4:]

    def static_eval(self):
        """Nimbus static evaluation in cp from the side to move."""
        self.send("eval")
        line = self._wait_for(lambda l: l if l.startswith("static eval: ") else None,
                              30, "static eval")
        return int(line.split()[2])

    def tb_wdl(self):
        """Syzygy WDL for the current position (-2..2) or None if unavailable."""
        self.send("tb")
        line = self._wait_for(lambda l: l if l.startswith("tb ") else None, 30, "tb")
        val = line.split()[1]
        return None if val == "na" else int(val)

    def _go_and_wait(self, cmd, timeout):
        self.send(cmd)

        def pred(line):
            if line.startswith("bestmove"):
                parts = line.split()
                return parts[1] if len(parts) > 1 else "0000"
            return False

        return self._wait_for(pred, timeout, "bestmove")

    def go_movetime(self, ms):
        return self._go_and_wait(f"go movetime {int(ms)}", ms / 1000.0 + 60)

    def go_clock(self, wtime, btime, winc, binc, movestogo=None):
        cmd = (f"go wtime {int(wtime)} btime {int(btime)} "
               f"winc {int(winc)} binc {int(binc)}")
        if movestogo:
            cmd += f" movestogo {int(movestogo)}"
        return self._go_and_wait(cmd, max(wtime, btime) / 1000.0 + 60)

    def analyze(self, fen, depth, movetime=None):
        """Return (bestmove, last info dict) for a position."""
        self.position(fen, [])
        if movetime:
            self.send(f"go movetime {int(movetime)}")
            timeout = movetime / 1000.0 + 60
        else:
            self.send(f"go depth {int(depth)}")
            timeout = max(60, depth * 3)
        last_info = {}

        def pred(line):
            nonlocal last_info
            if line.startswith("info "):
                info = parse_info(line)
                if "score" in info:
                    last_info = info
                return False
            if line.startswith("bestmove"):
                parts = line.split()
                return (parts[1] if len(parts) > 1 else None, last_info)
            return False

        return self._wait_for(pred, timeout, f"analysis bestmove at depth {depth}")

    def analyze_nodes(self, fen, nodes):
        """Return (bestmove, last info dict) for a fixed node count."""
        self.position(fen, [])
        self.send(f"go nodes {int(nodes)}")
        last_info = {}

        def pred(line):
            nonlocal last_info
            if line.startswith("info "):
                info = parse_info(line)
                if "score" in info:
                    last_info = info
                return False
            if line.startswith("bestmove"):
                parts = line.split()
                return (parts[1] if len(parts) > 1 else None, last_info)
            return False

        return self._wait_for(pred, 120.0, f"analysis bestmove at {nodes} nodes")

    def close(self):
        try:
            if self.proc.poll() is None:
                self.send("quit")
                try:
                    self.proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    self.proc.terminate()
                    try:
                        self.proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        self.proc.kill()
        except (EngineError, OSError):
            try:
                self.proc.kill()
            except OSError:
                pass


def core_fen(fen):
    return " ".join(fen.split()[:4])


def insufficient_material(fen):
    pieces = [c.lower() for c in fen.split()[0] if c.isalpha()]
    if any(p in "prq" for p in pieces):
        return False
    return sum(1 for p in pieces if p in "nb") <= 1


def result_for(score_white):
    if score_white > 0:
        return "1-0"
    if score_white < 0:
        return "0-1"
    return "1/2-1/2"


def print_live_move(ply_count, san):
    move_no = (ply_count + 1) // 2
    token = f"{move_no}.{san}" if ply_count % 2 == 1 else f"{move_no}...{san}"
    print(token, end=" ", flush=True)
    if ply_count % 10 == 0:
        print(flush=True)


def make_opening(referee, rng, opening_max):
    """Random legal opening line, length 2..opening_max."""
    length = rng.randint(2, opening_max) if opening_max >= 2 else 0
    moves = []
    while len(moves) < length:
        referee.position(START_FEN, moves)
        st = referee.status()
        if st["legal"] == 0:
            break
        moves.append(rng.choice(st["moves"]))
    return moves


def sprt_llr(results, elo0, elo1, draw_rate):
    """Trinomial SPRT log-likelihood ratio for results from side A's view."""
    if not results:
        return 0.0

    def probs(elo):
        s = 1.0 / (1.0 + 10.0 ** (-elo / 400.0))
        d = min(draw_rate, max(0.02, 2 * min(s, 1 - s) - 0.02))
        return (s - d / 2, d, 1 - s - d / 2)

    p0, p1 = probs(elo0), probs(elo1)
    idx = {"W": 0, "D": 1, "L": 2}
    return sum(math.log(p1[idx[r]] / p0[idx[r]]) for r in results)


def play_game(index, white, black, referee, movetime, max_plies, opening_max, rng,
              nimbus_tag, live=False, tc=None, opening_moves=None):
    white.ucinewgame()
    black.ucinewgame()

    moves = []
    plies = []
    pos_counts = {}
    termination = "max plies"
    clock = {True: tc["base"], False: tc["base"]} if tc else None

    # Paired mode reuses one opening line for both colours of the pair.
    opening = opening_moves if opening_moves is not None else \
        make_opening(referee, rng, opening_max)
    for mv in opening:
        referee.position(START_FEN, moves)
        st = referee.status()
        if mv not in st["moves"]:
            break
        san = referee.san(mv)
        plies.append({
            "uci": mv,
            "san": san,
            "fen_before": st["fen"],
            "engine": "opening",
            "opening": True,
        })
        moves.append(mv)
        if live:
            print_live_move(len(plies), san)

    while len(plies) < max_plies:
        referee.position(START_FEN, moves)
        st = referee.status()
        fen = st["fen"]
        core = core_fen(fen)
        pos_counts[core] = pos_counts.get(core, 0) + 1

        if st["legal"] == 0:
            if st["incheck"]:
                termination = "checkmate"
                return {
                    "index": index, "moves": moves, "plies": plies,
                    "fen": fen, "termination": termination,
                    "result": "0-1" if len(plies) % 2 == 0 else "1-0",
                }
            termination = "stalemate"
            return {
                "index": index, "moves": moves, "plies": plies,
                "fen": fen, "termination": termination, "result": "1/2-1/2",
            }

        if pos_counts[core] >= 3:
            return {
                "index": index, "moves": moves, "plies": plies,
                "fen": fen, "termination": "threefold repetition", "result": "1/2-1/2",
            }
        if int(fen.split()[4]) >= 100 or insufficient_material(fen):
            term = "fifty-move rule" if int(fen.split()[4]) >= 100 else "insufficient material"
            return {
                "index": index, "moves": moves, "plies": plies,
                "fen": fen, "termination": term, "result": "1/2-1/2",
            }

        is_white = len(plies) % 2 == 0
        engine = white if is_white else black
        engine.position(START_FEN, moves)
        used_ms = None
        try:
            if tc:
                t0 = time.monotonic()
                best = engine.go_clock(clock[True], clock[False], tc["inc"], tc["inc"],
                                       tc.get("movestogo"))
                used_ms = int((time.monotonic() - t0) * 1000)
                clock[is_white] -= used_ms
                clock[is_white] += tc["inc"]
            else:
                best = engine.go_movetime(movetime)
        except EngineError as exc:
            print(f"  game {index + 1}: engine error ({exc}); aborting game")
            return {
                "index": index, "moves": moves, "plies": plies,
                "fen": fen, "termination": f"engine error: {exc}",
                "result": "1/2-1/2", "error": True,
            }
        if best in (None, "0000", "(none)"):
            return {
                "index": index, "moves": moves, "plies": plies,
                "fen": fen, "termination": "no legal move reported",
                "result": "1/2-1/2", "error": True,
            }
        if best not in st["moves"]:
            return {
                "index": index, "moves": moves, "plies": plies,
                "fen": fen, "termination": f"illegal move reported: {best}",
                "result": "1/2-1/2", "error": True,
            }

        san = referee.san(best)
        plies.append({
            "uci": best,
            "san": san,
            "fen_before": fen,
            "engine": engine.name,
            "opening": False,
            "nimbus": engine.name.startswith(nimbus_tag),
            "ms": used_ms,
            "clock": clock[is_white] if tc else None,
        })
        moves.append(best)
        if live:
            print_live_move(len(plies), san)
        elif len(plies) % 20 == 0:
            print(".", end="", flush=True)

        if tc and clock[is_white] < 0:
            return {
                "index": index, "moves": moves, "plies": plies,
                "fen": fen, "termination": "time forfeit",
                "result": "0-1" if is_white else "1-0",
            }

    referee.position(START_FEN, moves)
    st = referee.status()
    return {
        "index": index, "moves": moves, "plies": plies,
        "fen": st["fen"], "termination": termination, "result": "1/2-1/2",
    }


def pgn_movetext(game):
    tokens = []
    for i, ply in enumerate(game["plies"]):
        if i % 2 == 0:
            tokens.append(f"{i // 2 + 1}.")
        tokens.append(ply["san"])
    tokens.append(game["result"])
    lines, current = [], ""
    for tok in tokens:
        if current and len(current) + 1 + len(tok) > 79:
            lines.append(current)
            current = tok
        else:
            current = f"{current} {tok}" if current else tok
    if current:
        lines.append(current)
    return "\n".join(lines)


def pgn_game(game, white_name, black_name, time_control):
    headers = [
        ('Event', 'Nimbus Fishtest'),
        ('Site', 'local'),
        ('Date', date.today().strftime('%Y.%m.%d')),
        ('Round', str(game['index'] + 1)),
        ('White', white_name),
        ('Black', black_name),
        ('Result', game['result']),
        ('TimeControl', time_control),
        ('Termination', game['termination']),
    ]
    head = "\n".join(f'[{k} "{v}"]' for k, v in headers)
    return f"{head}\n\n{pgn_movetext(game)}\n"


def classify(cpl):
    if cpl >= 300:
        return "blunder"
    if cpl >= 150:
        return "mistake"
    if cpl >= 50:
        return "inaccuracy"
    return "ok"


def analyse_games(games, sf, depth, referee, nimbus_tag, movetime):
    entries = []
    total = 0
    for game in games:
        if game.get("error"):
            continue
        for i, ply in enumerate(game["plies"]):
            if ply.get("opening") or not ply.get("nimbus"):
                continue
            total += 1
    done = 0
    for game in games:
        if game.get("error"):
            continue
        for i, ply in enumerate(game["plies"]):
            if ply.get("opening") or not ply.get("nimbus"):
                continue
            fen0 = ply["fen_before"]
            if i + 1 < len(game["plies"]):
                fen1 = game["plies"][i + 1]["fen_before"]
            else:
                fen1 = game["fen"]

            best, info0 = sf.analyze(fen0, depth, movetime)
            exp = score_cp(info0)
            played = ply["uci"]
            mate0 = info0.get("score") if info0.get("score_type") == "mate" else None

            if best == played:
                act, cpl = exp, 0
            else:
                _, info1 = sf.analyze(fen1, depth, movetime)
                act = -score_cp(info1)
                cpl = max(0, exp - act)

            if exp > 9000 and act > 9000:
                cpl = 0  # both lines lead to mate; the exact mate distance is noise

            best_san = ""
            if best and best not in ("0000", "(none)") and best != played:
                referee.position(fen0, [])
                best_san = referee.san(best)

            entry = {
                "game": game["index"] + 1,
                "ply": i,
                "move_no": i // 2 + 1,
                "side": "White" if i % 2 == 0 else "Black",
                "san": ply["san"],
                "uci": played,
                "best": best,
                "best_san": best_san,
                "eval_before": exp,
                "eval_after": act,
                "mate_before": mate0,
                "cpl": cpl,
                "class": classify(cpl),
                "fen": fen0,
                "pv": (info0.get("pv") or [])[:8],
            }
            entries.append(entry)
            done += 1
            if done % 10 == 0 or done == total:
                print(f"  analysed {done}/{total} Nimbus moves", flush=True)
    return entries


def summarise_stats(entries, cap=1000):
    if not entries:
        return {"moves": 0, "acpl": 0.0, "blunders": 0, "mistakes": 0, "inaccuracies": 0,
                "best_hits": 0}
    capped = [min(e["cpl"], cap) for e in entries]
    return {
        "moves": len(entries),
        "acpl": sum(capped) / len(capped),
        "blunders": sum(1 for e in entries if e["class"] == "blunder"),
        "mistakes": sum(1 for e in entries if e["class"] == "mistake"),
        "inaccuracies": sum(1 for e in entries if e["class"] == "inaccuracy"),
        "best_hits": sum(1 for e in entries if e["cpl"] == 0),
    }


def write_report(path, config, games, entries, stats, top):
    lines = []
    lines.append("# Nimbus Fishtest report")
    lines.append("")
    lines.append(f"- Mode: **{config['mode']}**")
    if config.get("tc"):
        lines.append(f"- Games: {config['games']}, TC: **{config['tc']}**, "
                     f"max plies: {config['max_plies']}")
    else:
        lines.append(f"- Games: {config['games']}, movetime: {config['movetime']} ms/move, "
                     f"max plies: {config['max_plies']}")
    lines.append(f"- Opening randomness: up to {config['opening_max']} random plies, seed {config['seed']}")
    if config.get("paired"):
        lines.append("- Paired openings: yes (every line played with both colours)")
    if config.get("sprt"):
        lines.append(f"- SPRT: H0 {config['sprt_elo0']:+.0f} Elo vs H1 {config['sprt']:+.0f} Elo "
                     f"(alpha=beta=0.05); {config.get('sprt_games')} games, "
                     f"verdict: {config.get('sprt_stopped') or 'no decision (max games)'}")
    if config.get("book"):
        lines.append(f"- Opening book: `{config['book']}`")
    if entries:
        if config.get("analyse_movetime"):
            lines.append(f"- Analysis: Stockfish, {config['analyse_movetime']} ms/position")
        else:
            lines.append(f"- Analysis: Stockfish, depth {config['analyse_depth']}")
    else:
        lines.append("- Analysis: disabled")
    lines.append("")

    if config["mode"] == "self":
        decisive_w = sum(1 for g in games if g["result"] == "1-0")
        decisive_b = sum(1 for g in games if g["result"] == "0-1")
        draws = sum(1 for g in games if g["result"] == "1/2-1/2")
        lines.append(f"## Results\n")
        lines.append(f"White wins: {decisive_w} | Black wins: {decisive_b} | Draws: {draws}")
    else:
        wins = draws = losses = 0
        for g in games:
            nimbus_white = g["white"].startswith(config["nimbus_tag"])
            if g["result"] == "1/2-1/2":
                draws += 1
            elif (g["result"] == "1-0") == nimbus_white:
                wins += 1
            else:
                losses += 1
        score = wins + draws / 2
        lines.append("## Results\n")
        lines.append(f"Nimbus: {wins} wins, {draws} draws, {losses} losses "
                     f"({score:.1f}/{len(games)} points)")
    lines.append("")

    lines.append("## Games\n")
    lines.append("| # | White | Black | Result | Plies | Termination |")
    lines.append("|---|-------|-------|--------|-------|-------------|")
    for g in games:
        lines.append(f"| {g['index'] + 1} | {g['white']} | {g['black']} | {g['result']} "
                     f"| {len(g['plies'])} | {g['termination']} |")
    lines.append("")

    if entries:
        lines.append("## Nimbus move quality\n")
        lines.append(f"- Moves analysed: {stats['moves']}")
        lines.append(f"- Average centipawn loss (capped at 1000): **{stats['acpl']:.1f}**")
        lines.append(f"- Played Stockfish's top move: {stats['best_hits']} / {stats['moves']} "
                     f"({100.0 * stats['best_hits'] / stats['moves']:.0f}%)")
        lines.append(f"- Inaccuracies (50-149 cp): {stats['inaccuracies']}")
        lines.append(f"- Mistakes (150-299 cp): {stats['mistakes']}")
        lines.append(f"- Blunders (300+ cp): {stats['blunders']}")
        lines.append("")

        worst = sorted(entries, key=lambda e: e["cpl"], reverse=True)[:top]
        if worst and worst[0]["cpl"] > 0:
            lines.append(f"## Worst moves (top {len(worst)})\n")
            for e in worst:
                if e["cpl"] < 50:
                    break
                marker = {"inaccuracy": "?!", "mistake": "?", "blunder": "??"}.get(e["class"], "")
                lines.append(f"### Game {e['game']}, move {e['move_no']} "
                             f"({e['side']}), played {e['san']}{marker}")
                lines.append("")
                lines.append(f"- Centipawn loss: **{min(e['cpl'], 1000)}** ({e['class']})")
                lines.append(f"- Eval before (Nimbus view): {fmt_eval(e['eval_before'])}"
                             + (f" (mate in {e['mate_before']})" if e.get("mate_before") else ""))
                lines.append(f"- Eval after: {fmt_eval(e['eval_after'])}")
                if e["best_san"]:
                    lines.append(f"- Stockfish preferred: **{e['best_san']}** (`{e['best']}`)")
                if e["pv"]:
                    lines.append(f"- Stockfish line: {' '.join(e['pv'])}")
                lines.append(f"- Position (FEN): `{e['fen']}`")
                lines.append("")

    lines.append("## Files")
    lines.append("")
    lines.append("- `games.pgn` - full games in PGN (SAN)")
    lines.append("- `report.md` - this report")
    lines.append("- `analysis.json` - raw per-move analysis data")
    lines.append("")

    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))


def main():
    ap = argparse.ArgumentParser(description="Nimbus Fishtest harness")
    ap.add_argument("--games", type=int, default=2)
    ap.add_argument("--mode", choices=["self", "stockfish"], default="self")
    ap.add_argument("--movetime", type=int, default=100, help="ms per move during play")
    ap.add_argument("--tc", default=None,
                    help="clock time control BASE+INC in seconds (e.g. 10+0.1); "
                         "overrides --movetime and exercises time management")
    ap.add_argument("--max-plies", type=int, default=300)
    ap.add_argument("--opening-plies", type=int, default=None,
                    help="random opening plies (2..N) to diversify games; "
                         "default 4, or 0 when --book is used")
    ap.add_argument("--book", default=None,
                    help="opening book file for Nimbus (enables OwnBook)")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--paired", action="store_true",
                    help="paired openings: every opening line is played twice, "
                         "once with each colour")
    ap.add_argument("--sprt", type=float, default=0.0, metavar="ELO",
                    help="sequential test: stop early once H1 (A is +ELO stronger "
                         "than H0, alpha=beta=0.05) is decided")
    ap.add_argument("--sprt-elo0", type=float, default=0.0, metavar="ELO",
                    help="H0 Elo for --sprt (default 0)")
    ap.add_argument("--sf-skill", type=int, default=3, help="Stockfish Skill Level 0-20")
    ap.add_argument("--sf-elo", type=int, default=0,
                    help="if >0 use UCI_LimitStrength/UCI_Elo instead of Skill Level")
    ap.add_argument("--analyze-depth", type=int, default=12)
    ap.add_argument("--analyze-movetime", type=int, default=0,
                    help="ms per analysis position (overrides --analyze-depth)")
    ap.add_argument("--no-analysis", action="store_true")
    ap.add_argument("--live", action="store_true",
                    help="print moves as they are played")
    ap.add_argument("--top", type=int, default=12, help="worst moves to list")
    ap.add_argument("--nimbus-option", action="append", default=[], metavar="NAME=VALUE",
                    help="extra UCI option for Nimbus (A side in self mode)")
    ap.add_argument("--b-option", action="append", default=[], metavar="NAME=VALUE",
                    help="extra UCI option for Nimbus B in self mode")
    ap.add_argument("--outdir", default=os.path.join(ROOT, "fishtest"))
    ap.add_argument("--nimbus", default=DEFAULT_NIMBUS)
    ap.add_argument("--nimbus-b", default=None,
                    help="second Nimbus binary for side B (self mode); default: same as --nimbus")
    ap.add_argument("--a-name", default="Nimbus (A)")
    ap.add_argument("--b-name", default="Nimbus (B)")
    ap.add_argument("--watch", action="store_true",
                    help="write <outdir>/match.log and run a live HTML scoreboard")
    ap.add_argument("--log-file", default=None,
                    help="also write all output to this log file")
    ap.add_argument("--open-scoreboard", action="store_true",
                    help="open the scoreboard in the browser (with --watch)")
    ap.add_argument("--stockfish", default=DEFAULT_SF)
    args = ap.parse_args()

    if args.mode == "stockfish" and not os.path.exists(args.stockfish):
        print(f"error: Stockfish not found at {args.stockfish}", file=sys.stderr)
        return 2
    if not args.no_analysis and not os.path.exists(args.stockfish):
        print(f"error: Stockfish (needed for analysis) not found at {args.stockfish}",
              file=sys.stderr)
        return 2

    os.makedirs(args.outdir, exist_ok=True)

    log_path = None
    if args.watch or args.log_file:
        log_path = args.log_file or os.path.join(args.outdir, "match.log")
        os.makedirs(os.path.dirname(os.path.abspath(log_path)), exist_ok=True)
        sys.stdout = _Tee(sys.__stdout__,
                          open(log_path, "w", encoding="utf-8", buffering=1))
    if args.watch:
        watch_out = os.path.join(args.outdir, "scoreboard.html")
        subprocess.Popen(
            [sys.executable, os.path.join(ROOT, "tools", "watch_match.py"),
             "--log", log_path, "--out", watch_out,
             "--a", args.a_name, "--b", args.b_name, "--forever"])
        print(f"scoreboard: {watch_out}", flush=True)
        if args.open_scoreboard and hasattr(os, "startfile"):
            def _open():
                for _ in range(30):
                    if os.path.exists(watch_out):
                        os.startfile(watch_out)
                        return
                    time.sleep(1)
            threading.Thread(target=_open, daemon=True).start()

    rng = random.Random(args.seed)

    tc = None
    if args.tc:
        try:
            base_s, _, inc_s = args.tc.partition("+")
            tc = {"base": int(round(float(base_s) * 1000)),
                  "inc": int(round(float(inc_s or 0) * 1000))}
        except ValueError:
            print("error: --tc must look like BASE+INC in seconds, e.g. 10+0.1",
                  file=sys.stderr)
            return 2

    nimbus_tag = "Nimbus"
    nimbus_opts = {"Hash": 64, "OwnBook": "false"}
    if args.book:
        nimbus_opts["OwnBook"] = "true"
        nimbus_opts["BookFile"] = os.path.abspath(args.book)
        print(f"Using opening book: {os.path.abspath(args.book)}")
    for opt in args.nimbus_option:
        name, _, value = opt.partition("=")
        nimbus_opts[name.strip()] = value.strip()
    nimbus_b_opts = dict(nimbus_opts)
    for opt in args.b_option:
        name, _, value = opt.partition("=")
        nimbus_b_opts[name.strip()] = value.strip()
    opening_plies = args.opening_plies if args.opening_plies is not None else \
        (0 if args.book else 4)

    nimbus_a = UciEngine(args.nimbus, args.a_name, dict(nimbus_opts))
    nimbus_b = None
    sf_play = None
    referee = None
    sf_analysis = None

    try:
        referee = UciEngine(args.nimbus, "Nimbus 1.0 (referee)", {"Hash": 16})

        if args.mode == "self":
            nimbus_b = UciEngine(args.nimbus_b or args.nimbus, args.b_name, nimbus_b_opts)
        else:
            sf_opts = {"Threads": 1, "Hash": 32}
            if args.sf_elo > 0:
                sf_opts["UCI_LimitStrength"] = "true"
                sf_opts["UCI_Elo"] = args.sf_elo
                sf_name = f"Stockfish (Elo {args.sf_elo})"
            else:
                sf_opts["Skill Level"] = args.sf_skill
                sf_name = f"Stockfish (Skill {args.sf_skill})"
            sf_play = UciEngine(args.stockfish, sf_name, sf_opts)

        games = []
        pace = f"TC={args.tc}" if tc else f"movetime={args.movetime}ms"
        print(f"Playing {args.games} game(s), mode={args.mode}, {pace}"
              + (", paired openings" if args.paired else ""))

        openings = []
        if args.paired:
            for _ in range((args.games + 1) // 2):
                openings.append(make_opening(referee, rng, opening_plies))

        results = []
        draws = 0
        sprt_stopped = None
        sprt_bound = math.log(0.95 / 0.05)
        for g in range(args.games):
            if args.mode == "self":
                white, white_name = (nimbus_a, args.a_name) if g % 2 == 0 else \
                                    (nimbus_b, args.b_name)
                black, black_name = (nimbus_b, args.b_name) if g % 2 == 0 else \
                                    (nimbus_a, args.a_name)
            else:
                if g % 2 == 0:
                    white, white_name = nimbus_a, args.a_name
                    black, black_name = sf_play, sf_name
                else:
                    white, white_name = sf_play, sf_name
                    black, black_name = nimbus_a, args.a_name

            t0 = time.time()
            opening = openings[g // 2] if args.paired else None
            game = play_game(g, white, black, referee, args.movetime, args.max_plies,
                             opening_plies, rng, nimbus_tag, args.live, tc, opening)
            game["white"] = white_name
            game["black"] = black_name
            games.append(game)
            print(f"\n  game {g + 1}: {game['result']} in {len(game['plies'])} plies "
                  f"({game['termination']}, {time.time() - t0:.1f}s)")

            if args.sprt > 0:
                res = game["result"]
                a_is_white = (g % 2 == 0)
                if res == "1/2-1/2":
                    results.append("D")
                    draws += 1
                else:
                    results.append("W" if ((res == "1-0") == a_is_white) else "L")
                llr = sprt_llr(results, args.sprt_elo0, args.sprt, draws / len(results))
                print(f"  SPRT: {len(results)} games, llr {llr:+.2f} "
                      f"(stop at ±{sprt_bound:.2f}), draws {100 * draws / len(results):.0f}%")
                if llr >= sprt_bound:
                    sprt_stopped = "H1 accepted (A stronger)"
                    break
                if llr <= -sprt_bound:
                    sprt_stopped = "H0 accepted (no gain)"
                    break
        if sprt_stopped:
            print(f"SPRT stopped after {len(results)} games: {sprt_stopped}")

        entries = []
        stats = {"moves": 0, "acpl": 0.0, "blunders": 0, "mistakes": 0,
                 "inaccuracies": 0, "best_hits": 0}
        if not args.no_analysis:
            print("Analysing Nimbus moves with Stockfish...")
            sf_analysis = UciEngine(args.stockfish, "Stockfish (analysis)",
                                    {"Threads": 1, "Hash": 128})
            entries = analyse_games(games, sf_analysis, args.analyze_depth, referee,
                                    nimbus_tag, args.analyze_movetime or None)
            stats = summarise_stats(entries)

        pgn_path = os.path.join(args.outdir, "games.pgn")
        tc_header = f"{args.tc}" if tc else f"movetime={args.movetime}ms"
        with open(pgn_path, "w", encoding="utf-8") as fh:
            for game in games:
                fh.write(pgn_game(game, game["white"], game["black"], tc_header) + "\n")

        config = {
            "mode": args.mode, "games": len(games), "movetime": args.movetime,
            "tc": args.tc if tc else None,
            "max_plies": args.max_plies, "opening_max": opening_plies,
            "book": os.path.abspath(args.book) if args.book else None,
            "seed": args.seed, "analyse_depth": args.analyze_depth,
            "analyse_movetime": args.analyze_movetime, "nimbus_tag": nimbus_tag,
            "paired": args.paired, "sprt": args.sprt, "sprt_elo0": args.sprt_elo0,
            "sprt_games": len(results) if args.sprt > 0 else None,
            "sprt_stopped": sprt_stopped,
        }
        report_path = os.path.join(args.outdir, "report.md")
        write_report(report_path, config, games, entries, stats, args.top)

        with open(os.path.join(args.outdir, "analysis.json"), "w", encoding="utf-8") as fh:
            json.dump({"config": config, "stats": stats, "entries": entries}, fh, indent=1)

        print(f"PGN: {pgn_path}")
        print(f"Report: {report_path}")
        if entries:
            print(f"ACPL: {stats['acpl']:.1f} cp over {stats['moves']} moves, "
                  f"blunders: {stats['blunders']}, mistakes: {stats['mistakes']}, "
                  f"inaccuracies: {stats['inaccuracies']}")
        return 0
    finally:
        for engine in (sf_analysis, sf_play, nimbus_b, nimbus_a, referee):
            if engine is not None:
                engine.close()


if __name__ == "__main__":
    sys.exit(main())
