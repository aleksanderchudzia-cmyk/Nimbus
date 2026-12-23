#!/usr/bin/env python3
"""Live scoreboard for a running fishtest match.

Tails the match log, parses per-game results and SPRT lines, and rewrites a
self-refreshing HTML page so the match can be watched in a browser.

Usage:
    python tools/watch_match.py --log fishtest_v3_ltc.log \
        --out build/ab_v3_ltc/scoreboard.html --a "Nimbus 2.0" --b "Nimbus 3.0"

The page shows plain verdicts: score % per side, Elo diff with a 95% CI and
an explicit STARY/NOWY verdict, plus progress and ETA. Odd game numbers have
A (old engine) as White.
"""

import argparse
import html
import math
import os
import re
import time

GAME_RE = re.compile(
    r"game (\d+): (\S+) in (\d+) plies \((.*?), ([\d.]+)s\)")
SPRT_RE = re.compile(
    r"SPRT: (\d+) games, llr ([+-][\d.]+) \(stop at .([\d.]+)\), draws (\d+)%")
TOTAL_RE = re.compile(r"Playing (\d+) game\(s\)")
DONE_MARKERS = ("Report: ", "SPRT stopped")


def parse_log(path):
    games = []
    sprt = None
    stopped = None
    total = None
    if not os.path.exists(path):
        return games, sprt, stopped, total
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            lines = fh.readlines()
    except OSError:
        return games, sprt, stopped, total
    for line in lines:
        m = TOTAL_RE.search(line)
        if m:
            total = int(m.group(1))
            continue
        m = GAME_RE.search(line)
        if m:
            games.append({
                "n": int(m.group(1)),
                "res": m.group(2),
                "plies": int(m.group(3)),
                "term": m.group(4),
                "secs": float(m.group(5)),
            })
            continue
        m = SPRT_RE.search(line)
        if m:
            sprt = {"games": int(m.group(1)), "llr": float(m.group(2)),
                    "bound": float(m.group(3)), "draws": int(m.group(4))}
            continue
        if "SPRT stopped" in line:
            stopped = line.strip()
    return games, sprt, stopped, total


def side_result(g, side):
    """Per-game score (1 / 0.5 / 0) for side 'A' or 'B'."""
    if g["res"] == "1/2-1/2":
        return 0.5
    a_white = (g["n"] % 2 == 1)
    a_won = (g["res"] == "1-0") == a_white
    return 1.0 if (side == "A") == a_won else 0.0


def stats(games, side):
    xs = [side_result(g, side) for g in games]
    n = len(xs)
    if n == 0:
        return {"n": 0, "s": 0.0, "w": 0, "d": 0, "l": 0,
                "elo": 0.0, "elo_lo": 0.0, "elo_hi": 0.0}
    s = sum(xs) / n
    w = sum(1 for x in xs if x == 1.0)
    d = sum(1 for x in xs if x == 0.5)
    l = n - w - d
    var = sum((x - s) ** 2 for x in xs) / max(1, n - 1)
    se = math.sqrt(var / n)
    lo, hi = max(0.0, s - 1.96 * se), min(1.0, s + 1.96 * se)

    def elo(x):
        x = min(max(x, 1e-6), 1 - 1e-6)
        return 400.0 * math.log10(x / (1 - x))

    return {"n": n, "s": s, "w": w, "d": d, "l": l,
            "elo": elo(s), "elo_lo": elo(lo), "elo_hi": elo(hi)}


def render(a_name, b_name, games, sprt, stopped, total, log_name, refresh):
    sa, sb = stats(games, "A"), stats(games, "B")
    n = len(games)
    pct_a = 100.0 * sa["s"] if n else 0.0
    pct_b = 100.0 * sb["s"] if n else 0.0

    if n and sa["elo_lo"] > 0:
        verdict, vclass = "STARY LEPSZY", "bad"
    elif n and sa["elo_hi"] < 0:
        verdict, vclass = "NOWY LEPSZY", "good"
    else:
        verdict, vclass = "NIEROZSTRZYGNIĘTE", "wait"

    elo_txt = f"{sa['elo']:+.0f}"
    elo_ci = f"95% CI {sa['elo_lo']:+.0f} .. {sa['elo_hi']:+.0f}"

    if sprt:
        llr_html = (f"{sprt['llr']:+.2f} / &plusmn;{sprt['bound']:.2f}"
                    f" &nbsp;({sprt['draws']}% draws)")
    else:
        llr_html = "—"

    progress = f"{n}" + (f" / {total}" if total else "")
    eta = "—"
    if total and n and len(games) >= 4:
        recent = games[-20:]
        avg = sum(g["secs"] for g in recent) / len(recent)
        remain = max(0, total - n) * avg
        eta = f"~{int(remain // 3600)}h {int(remain % 3600 // 60):02d}m"
    elif total:
        eta = "liczę…"

    rows = []
    for g in games[-24:][::-1]:
        a_white = (g["n"] % 2 == 1)
        white = a_name if a_white else b_name
        black = b_name if a_white else a_name
        pts = side_result(g, "A")
        res = "R" if pts == 0.5 else ("1-0" if g["res"] == "1-0" else "0-1")
        rows.append(
            f"<tr><td>{g['n']}</td><td>{html.escape(white)}</td>"
            f"<td class='res'>{res}</td><td>{html.escape(black)}</td>"
            f"<td class='res'>{'½' if pts == 0.5 else ('+' if pts == 1 else '−')}</td>"
            f"<td>{g['plies']}</td><td>{html.escape(g['term'])}</td>"
            f"<td>{g['secs']:.1f}s</td></tr>")
    table = "\n".join(rows) if rows else \
        "<tr><td colspan='8'>brak partii — mecz startuje…</td></tr>"

    done = f"<p class='done'>{html.escape(stopped)}</p>" if stopped else ""
    stamp = time.strftime("%H:%M:%S")
    return f"""<!DOCTYPE html>
<html lang="pl"><head><meta charset="utf-8">
<meta http-equiv="refresh" content="{refresh}">
<title>Nimbus — {html.escape(a_name)} vs {html.escape(b_name)}</title>
<style>
 body {{ font-family: system-ui, sans-serif; background:#12151a; color:#e6e8eb;
        margin:0; padding:24px; }}
 h1 {{ font-size:20px; margin:0 0 4px; }}
 .sub {{ color:#8b93a1; font-size:13px; margin-bottom:18px; }}
 .cards {{ display:flex; gap:16px; flex-wrap:wrap; margin-bottom:18px; }}
 .card {{ background:#1b2027; border:1px solid #2a313b; border-radius:10px;
          padding:12px 16px; min-width:150px; }}
 .big {{ font-size:30px; font-weight:700; }}
 .mini {{ font-size:16px; font-weight:600; }}
 .lbl {{ color:#8b93a1; font-size:12px; text-transform:uppercase;
         letter-spacing:.06em; }}
 .good .big {{ color:#7ee08a; }}
 .bad .big {{ color:#f0716f; }}
 .wait .big {{ color:#e8c268; }}
 table {{ border-collapse:collapse; width:100%; max-width:900px; }}
 th, td {{ text-align:left; padding:5px 10px; font-size:13px;
           border-bottom:1px solid #232a33; }}
 th {{ color:#8b93a1; font-weight:600; }}
 .res {{ font-family:ui-monospace, monospace; }}
 .done {{ color:#7ee08a; font-weight:600; }}
 footer {{ margin-top:16px; color:#5c6572; font-size:12px; }}
</style></head><body>
<h1>{html.escape(a_name)} &nbsp;vs&nbsp; {html.escape(b_name)}</h1>
<div class="sub">A = STARY (deployed), B = NOWY (kandydat) &middot; log: {html.escape(log_name)}
 &middot; odświeżanie co {refresh}s &middot; {stamp}</div>
<div class="cards">
 <div class="card"><div class="lbl">STARY {html.escape(a_name)}</div>
   <div class="big">{pct_a:.1f}%</div>
   <div class="sub">W {sa['w']} / R {sa['d']} / P {sa['l']}</div></div>
 <div class="card"><div class="lbl">NOWY {html.escape(b_name)}</div>
   <div class="big">{pct_b:.1f}%</div>
   <div class="sub">W {sb['w']} / R {sb['d']} / P {sb['l']}</div></div>
 <div class="card"><div class="lbl">Elo starego vs nowego</div>
   <div class="big">{elo_txt}</div><div class="sub">{elo_ci}</div></div>
 <div class="card {vclass}"><div class="lbl">Werdykt</div>
   <div class="big">{verdict}</div>
   <div class="sub">przy {n} partiach</div></div>
 <div class="card"><div class="lbl">postęp</div>
   <div class="mini">{progress}</div><div class="sub">ETA {eta}</div></div>
 <div class="card"><div class="lbl">SPRT LLR</div>
   <div class="mini">{llr_html}</div></div>
</div>
{done}
<table><tr><th>#</th><th>białe</th><th>wynik</th><th>czarne</th><th>pkt</th>
<th>plies</th><th>koniec</th><th>czas</th></tr>
{table}
</table>
<footer>Punkt dla strony: + = wygrał STARY, − = wygrał NOWY, ½ = remis.
 Werdykt liczony z 95% przedziałem ufności Elo; przy partiach sparowanych
 przedział jest lekko optymistyczny. Po zakończeniu: report.md i games.pgn.</footer>
</body></html>
"""


def main():
    ap = argparse.ArgumentParser(description="Live scoreboard for a fishtest log")
    ap.add_argument("--log", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--a", default="Nimbus A (stary)")
    ap.add_argument("--b", default="Nimbus B (nowy)")
    ap.add_argument("--refresh", type=int, default=5)
    ap.add_argument("--interval", type=float, default=3.0)
    ap.add_argument("--forever", action="store_true",
                    help="keep running even after the match finishes")
    args = ap.parse_args()

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    print(f"watching {args.log} -> {args.out}", flush=True)
    while True:
        games, sprt, stopped, total = parse_log(args.log)
        page = render(args.a, args.b, games, sprt, stopped, total, args.log,
                      args.refresh)
        tmp = args.out + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(page)
        os.replace(tmp, args.out)
        done = bool(stopped) or any(
            s in open(args.log, encoding="utf-8", errors="replace").read()
            for s in ("Report:",)) if os.path.exists(args.log) else False
        if done and not args.forever:
            print("match finished, scoreboard final", flush=True)
            return 0
        time.sleep(args.interval)


if __name__ == "__main__":
    raise SystemExit(main())
