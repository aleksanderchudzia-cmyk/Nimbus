#!/usr/bin/env python3
"""Staged, resume-friendly NNUE v8 pipeline: H2=64, 4 output buckets, labels
from a deeper Stockfish datagen run and result-boosted sampling.

Stages (data/nnue_v8_state.json): wait_v7 -> datagen -> train -> probe -> ab
-> done.  Every invocation skips finished stages and retries an interrupted
one, so shutting the PC down mid-stage is safe.  Launched at logon by
NimbusNNUEResume.vbs and safe to run manually.
"""
import datetime
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)

PY = r"C:/Users/Komputer/AppData/Local/Python/pythoncore-3.15-64/python.exe"
LOG = os.path.join(ROOT, "data", "nnue_v8_pipeline.log")
STATE = os.path.join(ROOT, "data", "nnue_v8_state.json")
LOCK = os.path.join(ROOT, "data", "nnue_v8_running.lock")
V7_LOG = os.path.join(ROOT, "data", "nnue512_pipeline.log")
ENGINE = os.path.join(ROOT, "build", "nimbus_nnue64.exe")
NET = os.path.join(ROOT, "nets", "nimbus_v8.nnue")
DATA3 = os.path.join(ROOT, "data", "nnue_self_v3.txt")
AB_DIR = os.path.join(ROOT, "fishtest_nnue_v8_ab")
AB_CHUNKS = 4
CHUNK_GAMES = 100
SEED = 6363
SPRT_BOUND = math.log(19.0)

HEAVY = r"fishtest\.py|train_nnue\.py|gen_nnue_data\.py"


def log(msg):
    line = "[v8] %s %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg)
    with open(LOG, "a", encoding="utf-8") as fh:
        fh.write(line + "\n")
    print(line, flush=True)


def touch_lock():
    with open(LOCK, "w", encoding="utf-8") as fh:
        fh.write(str(os.getpid()))


def load_state():
    try:
        with open(STATE, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {"stage": "wait_v7", "ab_chunks_done": 0}


def save_state(state):
    with open(STATE, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=1)


def ps(script):
    r = subprocess.run(["powershell", "-NoProfile", "-Command", script],
                       capture_output=True, text=True)
    return r.stdout


def pids(pattern):
    out = ps("Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'python.exe' "
             "-and $_.CommandLine -match '%s' } | ForEach-Object { $_.ProcessId }"
             % pattern)
    return [int(x) for x in out.split() if x.strip().isdigit()]


def kill(pattern):
    found = pids(pattern)
    if found:
        ps("Stop-Process -Id %s -Force -ErrorAction SilentlyContinue"
           % ",".join(str(p) for p in found))
    return found


def run(cmd, env_extra=None):
    env = os.environ.copy()
    if env_extra:
        env.update(env_extra)
    return subprocess.call(cmd, cwd=ROOT, env=env)


# ---------------------------------------------------------------- stages

def stage_wait_v7():
    """Wait for the running v7 pipeline to finish; kill its appended TM match.

    The v7 chain launches its TM match in the same second its A/B exits, so a
    single quiet poll is not enough: confirm quiet once more a minute later.
    """
    while True:
        touch_lock()
        tm = kill(r"fishtest_tm35_ab3")
        if tm:
            log("wait_v7: killed the v7 chain TM match (pids %s)" % tm)
        busy = pids(HEAVY)
        if not busy:
            log("wait_v7: quiet, re-checking in 60s")
            time.sleep(60)
            touch_lock()
            tm = kill(r"fishtest_tm35_ab3")
            if tm:
                log("wait_v7: killed the v7 chain TM match (pids %s)" % tm)
            busy = pids(HEAVY)
            if not busy:
                log("wait_v7: no heavy jobs running, proceeding")
                return True
        log("wait_v7: %d heavy job(s) running, waiting 60s" % len(busy))
        time.sleep(60)


def stage_datagen():
    log("datagen: start (SF depth 12, 2 labellers, append to v3)")
    rc = run([PY, "-u", "tools/gen_nnue_data.py", "--games", "1500",
              "--movetime", "8", "--max-plies", "100", "--label-depth", "12",
              "--label-workers", "2", "--material-frac", "0.2",
              "--output", "data/nnue_self_v3.txt", "--append",
              "--seed", "424242"])
    sz = os.path.getsize(DATA3) if os.path.exists(DATA3) else 0
    log("datagen: rc=%d bytes=%d" % (rc, sz))
    return rc == 0 and sz > 2_000_000


def stage_train():
    log("train: start (H2=64, buckets=4, result boost 3x)")
    rc = run([PY, "-u", "tools/train_nnue.py", "--features", "kp768",
              "--h2", "64", "--buckets", "4", "--sample-result-boost", "3",
              "--lambda-result", "0.7", "--epochs", "12",
              "--max-positions", "3000000",
              "--data", "data/nnue_self_v1_h.txt,data/nnue_self_v2.txt,"
                        "data/nnue_self_v3.txt",
              "--out", "nets/nimbus_v8.nnue"],
             {"OMP_NUM_THREADS": "8", "OPENBLAS_NUM_THREADS": "8"})
    sz = os.path.getsize(NET) if os.path.exists(NET) else 0
    log("train: rc=%d net=%d bytes" % (rc, sz))
    return rc == 0 and sz > 800_000


def stage_probe():
    script = (
        "uci\nsetoption name OwnBook value false\n"
        "setoption name UseNNUE value true\n"
        "setoption name EvalFile value %s\n"
        "setoption name EvalParams value params/eval_candidate.txt\n"
        "isready\n"
        "position startpos\ngo depth 1\n"
        "position fen 4k3/8/8/8/8/8/8/3QK3 w - - 0 1\ngo depth 1\n"
        "position fen 3qk3/8/8/8/8/8/8/4K3 b - - 0 1\ngo depth 1\n"
        "quit\n" % NET)
    r = subprocess.run([ENGINE], input=script, capture_output=True, text=True,
                       cwd=ROOT)
    out = r.stdout + r.stderr
    if "NNUE not loaded" in out:
        log("probe: net failed to load")
        log(out.strip()[:2000])
        return False
    scores = [int(x) for x in re.findall(r"score cp (-?\d+)", out)][:3]
    log("probe: depth-1 scores (startpos, KQ-white, KQ-black): %s" % scores)
    if len(scores) != 3:
        log("probe: FAIL, could not parse scores")
        return False
    ok = (abs(scores[0]) <= 150 and scores[1] >= 500 and scores[2] >= 500
          and abs(scores[1] - scores[2]) <= 80)
    log("probe: %s" % ("OK" if ok else "FAIL material/scale sanity"))
    return ok


def stage_ab(state):
    for i in range(state.get("ab_chunks_done", 0), AB_CHUNKS):
        touch_lock()
        d = os.path.join(AB_DIR, "chunk_%02d" % (i + 1))
        if os.path.exists(d):
            shutil.rmtree(d)
        os.makedirs(d)
        log("ab: chunk %d/%d start (%d games @ %dms)"
            % (i + 1, AB_CHUNKS, CHUNK_GAMES, 100))
        rc = run([PY, "-u", "tools/fishtest.py", "--mode", "self", "--paired",
                  "--no-analysis", "--movetime", "100",
                  "--games", str(CHUNK_GAMES), "--seed", str(SEED + i),
                  "--nimbus", ENGINE, "--nimbus-b", ENGINE,
                  "--nimbus-option", "UseNNUE=false",
                  "--b-option", "UseNNUE=true", "--b-option", "EvalFile=" + NET,
                  "--nimbus-option", "EvalParams=params/eval_candidate.txt",
                  "--b-option", "EvalParams=params/eval_candidate.txt",
                  "--a-name", "PeSTO-512", "--b-name", "NNUE512-v8-buck4",
                  "--outdir", d, "--log-file", os.path.join(d, "match.log")])
        if rc != 0:
            log("ab: chunk %d rc=%d, retry next run" % (i + 1, rc))
            return False
        state["ab_chunks_done"] = i + 1
        save_state(state)
        log("ab: chunk %d done" % (i + 1))
    return True


# ---------------------------------------------------------------- tally

def collect_games():
    games = {}
    for i in range(AB_CHUNKS):
        p = os.path.join(AB_DIR, "chunk_%02d" % (i + 1), "match.log")
        if not os.path.exists(p):
            continue
        with open(p, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                m = re.search(r"game (\d+): (\S+)", line)
                if m:
                    games[(i, int(m.group(1)))] = m.group(2)
    return games


def sprt_llr(seq, elo0, elo1, draw_rate):
    def probs(elo):
        s = 1.0 / (1.0 + 10.0 ** (-elo / 400.0))
        dd = min(draw_rate, max(0.02, 2 * min(s, 1 - s) - 0.02))
        return (s - dd / 2, dd, 1 - s - dd / 2)

    p0, p1 = probs(elo0), probs(elo1)
    idx = {"W": 0, "D": 1, "L": 2}
    return sum(math.log(p1[idx[r]] / p0[idx[r]]) for r in seq)


def finish(state):
    games = collect_games()
    seq = []
    w = l = d = 0
    pts = []
    for (_, n), res in sorted(games.items()):
        if res == "1/2-1/2":
            d += 1
            seq.append("D")
        elif (res == "1-0") == (n % 2 == 0):  # candidate is B; n even -> B White
            w += 1
            seq.append("W")
        else:
            l += 1
            seq.append("L")
        pts.append(1.0 if seq[-1] == "W" else 0.0 if seq[-1] == "L" else 0.5)
    n = w + l + d
    if n == 0:
        log("finish: no games")
        return
    score = (w + 0.5 * d) / n
    elo = -400.0 * math.log10(1.0 / score - 1.0) if 0 < score < 1 else 0.0
    mean = sum(pts) / n
    var = sum((p - mean) ** 2 for p in pts) / max(1, n - 1)
    se = math.sqrt(var / n)
    lo = max(1e-4, min(1 - 1e-4, score - 1.96 * se))
    hi = max(1e-4, min(1 - 1e-4, score + 1.96 * se))

    def elo_of(s):
        return -400.0 * math.log10(1.0 / s - 1.0)

    dr = d / n
    llr = sprt_llr(seq, 0.0, 20.0, dr)
    with open(os.path.join(AB_DIR, "points.csv"), "w", encoding="utf-8") as fh:
        fh.write("n,w,l,d\n")
        cw = cl = cd = 0
        for i, r in enumerate(seq, start=1):
            cw += r == "W"
            cl += r == "L"
            cd += r == "D"
            fh.write("%d,%d,%d,%d\n" % (i, cw, cl, cd))
        # note: points.csv uses candidate wins/losses as fishtest report does
    with open(os.path.join(AB_DIR, "llr.csv"), "w", encoding="utf-8") as fh:
        fh.write("n,llr\n")
        for i in range(1, n + 1):
            fh.write("%d,%.3f\n" % (i, sprt_llr(seq[:i], 0.0, 20.0, dr)))
    verdict = ("ACCEPT" if score >= 0.525 else
               "REJECT" if score <= 0.475 else "INCONCLUSIVE")
    summary = ("NNUE v8 (H2=64, 4 buckets) vs PeSTO: %dW-%dL-%dD, score %.1f%%, "
               "Elo %+.0f (95%% CI %+.0f..%+.0f), LLR %.2f, verdict %s"
               % (w, l, d, 100 * score, elo, elo_of(lo), elo_of(hi), llr, verdict))
    log("finish: " + summary)
    with open(os.path.join(AB_DIR, "summary.txt"), "w", encoding="utf-8") as fh:
        fh.write(summary + "\n")
    return summary


def main():
    touch_lock()
    state = load_state()
    log("start at stage '%s'" % state["stage"])
    stages = ["wait_v7", "datagen", "train", "probe", "ab"]
    while state["stage"] != "done":
        st = state["stage"]
        if st not in stages:
            log("unknown stage %r, resetting to wait_v7" % st)
            state["stage"] = "wait_v7"
            save_state(state)
            continue
        touch_lock()
        if st == "wait_v7":
            ok = stage_wait_v7()
        elif st == "datagen":
            ok = stage_datagen()
        elif st == "train":
            ok = stage_train()
        elif st == "probe":
            ok = stage_probe()
        else:
            ok = stage_ab(state)
        if not ok:
            log("stage '%s' did not finish; will retry on the next run" % st)
            return 1
        idx = stages.index(st)
        state["stage"] = stages[idx + 1] if idx + 1 < len(stages) else "done"
        save_state(state)
        log("stage -> %s" % state["stage"])
    finish(state)
    return 0


if __name__ == "__main__":
    sys.exit(main())
