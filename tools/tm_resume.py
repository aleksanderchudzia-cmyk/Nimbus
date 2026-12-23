#!/usr/bin/env python3
"""Resume-friendly TM A/B in small chunks: Nimbus 3.3 vs 3.5 TM, TC 30+0.5.

Runs at Windows logon (Task Scheduler -> run_tm_resume.ps1). Each invocation
plays one chunk of CHUNK_GAMES, merges all chunk logs, and stops writing new
chunks when the SPRT bound is crossed or the total game budget is reached.
Partial chunks from previous sessions (PC shut down mid-run) still count:
every completed "game N:" line is merged by (chunk, game number).
"""
import glob
import math
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)

PY = sys.executable
CHUNK_DIR = os.path.join(ROOT, "fishtest_tm35_chunks")
LOG = os.path.join(ROOT, "data", "tm_resume.log")
DONE = os.path.join(ROOT, "data", "tm35_done.txt")
NNUE_LOCK = os.path.join(ROOT, "data", "nnue_v8_running.lock")
TOTAL_GAMES = 120
CHUNK_GAMES = 15
TC = "30+0.5"
SPRT_BOUND = math.log(0.95 / 0.05)
SESSION_LIMIT = 3 * 3600  # wall-clock cap per invocation; chunks keep going until then


def log(msg):
    line = "%s %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg)
    with open(LOG, "a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def busy_process_count():
    """Count heavy Nimbus jobs so a chunk never races a training run or match."""
    cmd = ("(Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'python.exe' "
           "-and $_.CommandLine -match "
           "'fishtest\\.py|train_nnue\\.py|gen_nnue_data\\.py' } | "
           "Measure-Object).Count")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", cmd],
                             capture_output=True, text=True, timeout=60).stdout
        return int(out.strip() or 0)
    except Exception:
        return 0


def collect_games():
    games = {}
    for path in glob.glob(os.path.join(CHUNK_DIR, "chunk_*", "match.log")):
        cid = os.path.basename(os.path.dirname(path))
        with open(path, encoding="utf-8", errors="replace") as fh:
            for m in re.finditer(r"game (\d+): (\S+)", fh.read()):
                games[(cid, int(m.group(1)))] = m.group(2)
    return games


def tally(games):
    """Candidate (B = 3.5 TM) perspective. Odd game = A White in paired mode."""
    w = l = d = 0
    for (cid, n), res in sorted(games.items()):
        if res == "1/2-1/2":
            d += 1
        elif (res == "1-0") == (n % 2 == 1):  # A (White on odd games) won
            l += 1
        else:
            w += 1
    return w, l, d


def sprt_llr(resseq, elo0, elo1, draw_rate):
    def probs(elo):
        s = 1.0 / (1.0 + 10.0 ** (-elo / 400.0))
        dd = min(draw_rate, max(0.02, 2 * min(s, 1 - s) - 0.02))
        return (s - dd / 2, dd, 1 - s - dd / 2)

    p0, p1 = probs(elo0), probs(elo1)
    idx = {"W": 0, "D": 1, "L": 2}
    return sum(math.log(p1[idx[r]] / p0[idx[r]]) for r in resseq)


def candidate_sequence(games):
    seq = []
    for (cid, n), res in sorted(games.items()):
        if res == "1/2-1/2":
            seq.append("D")
        elif (res == "1-0") == (n % 2 == 1):
            seq.append("L")
        else:
            seq.append("W")
    return seq


def write_done(reason, games):
    w, l, d = tally(games)
    n = w + l + d
    score = (w + 0.5 * d) / n if n else 0.5
    seq = candidate_sequence(games)
    llr = sprt_llr(seq, 0.0, 20.0, d / n) if n else 0.0
    with open(DONE, "w", encoding="utf-8") as fh:
        fh.write("%s\n" % reason)
        fh.write("games=%d W=%d L=%d D=%d score=%.1f%% llr=%.2f\n"
                 % (n, w, l, d, 100.0 * score, llr))
    log("DONE: %s (N=%d W=%d L=%d D=%d score %.1f%% llr %.2f)"
        % (reason, n, w, l, d, 100.0 * score, llr))


def stop_reason(games):
    n = len(games)
    if not n:
        return None
    _, _, d = tally(games)
    llr = sprt_llr(candidate_sequence(games), 0.0, 20.0, d / n)
    if abs(llr) >= SPRT_BOUND:
        return "SPRT bound crossed (%.2f)" % llr
    if n >= TOTAL_GAMES:
        return "game budget reached"
    return None


def main():
    if os.path.exists(DONE):
        return 0
    try:
        if time.time() - os.path.getmtime(NNUE_LOCK) < 2 * 3600:
            log("skip: NNUE v8 pipeline is active")
            return 0
    except OSError:
        pass
    if busy_process_count() > 0:
        log("skip: another heavy job is running")
        return 0

    games = collect_games()
    n = len(games)
    w, l, d = tally(games)
    log("start: %d games recorded (W %d / L %d / D %d)" % (n, w, l, d))
    reason = stop_reason(games)
    if reason:
        write_done(reason, games)
        return 0

    session_start = time.time()
    while time.time() - session_start < SESSION_LIMIT:
        games = collect_games()
        n = len(games)
        os.makedirs(CHUNK_DIR, exist_ok=True)
        cid = len(glob.glob(os.path.join(CHUNK_DIR, "chunk_*"))) + 1
        chunk_dir = os.path.join(CHUNK_DIR, "chunk_%02d" % cid)
        os.makedirs(chunk_dir, exist_ok=True)
        games_to_play = min(CHUNK_GAMES, TOTAL_GAMES - n)
        log("playing chunk %02d: %d games at TC %s" % (cid, games_to_play, TC))

        cmd = [
            PY, "-u", os.path.join(ROOT, "tools", "fishtest.py"),
            "--mode", "self", "--paired", "--no-analysis", "--tc", TC,
            "--games", str(games_to_play), "--seed", str(7000 + cid),
            "--nimbus", os.path.join(ROOT, "build", "nimbus_33_dtz.exe"),
            "--nimbus-b", os.path.join(ROOT, "build", "nimbus_35_tm.exe"),
            "--nimbus-option", "EvalParams=params/eval_candidate.txt",
            "--b-option", "EvalParams=params/eval_candidate.txt",
            "--a-name", "Nimbus-3.3", "--b-name", "Nimbus-3.5-TM",
            "--outdir", chunk_dir,
            "--log-file", os.path.join(chunk_dir, "match.log"),
        ]
        try:
            subprocess.run(cmd, cwd=ROOT, timeout=6 * 3600)
        except subprocess.TimeoutExpired:
            log("chunk %02d timed out" % cid)

        games = collect_games()
        n = len(games)
        w, l, d = tally(games)
        score = (w + 0.5 * d) / n if n else 0.5
        llr = sprt_llr(candidate_sequence(games), 0.0, 20.0, d / n) if n else 0.0
        log("after chunk %02d: N=%d W=%d L=%d D=%d score %.1f%% llr %.2f"
            % (cid, n, w, l, d, 100.0 * score, llr))

        reason = stop_reason(games)
        if reason:
            write_done(reason, games)
            return 0
    log("session limit reached, stopping for this run")
    return 0


if __name__ == "__main__":
    if "--dry" in sys.argv:
        g = collect_games()
        print("games:", len(g), "tally:", tally(g))
        sys.exit(0)
    sys.exit(main())
