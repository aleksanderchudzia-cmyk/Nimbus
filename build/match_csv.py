import math
import re
import sys
from pathlib import Path


def sprt_llr(seq, elo0, elo1, draw_rate):
    def probs(elo):
        s = 1.0 / (1.0 + 10.0 ** (-elo / 400.0))
        dd = min(draw_rate, max(0.02, 2 * min(s, 1 - s) - 0.02))
        return (s - dd / 2, dd, 1 - s - dd / 2)

    p0, p1 = probs(elo0), probs(elo1)
    idx = {"W": 0, "D": 1, "L": 2}
    return sum(math.log(p1[idx[r]] / p0[idx[r]]) for r in seq)


def main():
    log_path = Path(sys.argv[1])
    out_dir = Path(sys.argv[2])
    cand_is_a = sys.argv[3] != "b" if len(sys.argv) > 3 else True
    games = {}
    for line in log_path.read_text(errors="replace").splitlines():
        m = re.search(r"game (\d+): (\S+)", line)
        if m:
            games[int(m.group(1))] = m.group(2)
    seq = []
    cw = cl = cd = 0
    rows = []
    for n in sorted(games):
        res = games[n]
        white_won = res == "1-0"
        black_won = res == "0-1"
        if res == "1/2-1/2":
            r = "D"
            cd += 1
        else:
            cand_white = (n % 2 == 1) == cand_is_a
            cand_won = white_won if cand_white else black_won
            r = "W" if cand_won else "L"
            if r == "W":
                cw += 1
            else:
                cl += 1
        seq.append(r)
        rows.append("%d,%d,%d,%d" % (n, cw, cl, cd))
    n = len(seq)
    if n == 0:
        raise SystemExit("no games")
    dr = cd / n
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "points.csv").write_text("n,w,l,d\n" + "\n".join(rows) + "\n", encoding="utf-8")
    llr_lines = ["%d,%.3f" % (i, sprt_llr(seq[:i], 0.0, 20.0, dr)) for i in range(1, n + 1)]
    (out_dir / "llr.csv").write_text("n,llr\n" + "\n".join(llr_lines) + "\n", encoding="utf-8")
    print("games %d, W-L-D %d-%d-%d, llr %.2f" % (n, cw, cl, cd, sprt_llr(seq, 0.0, 20.0, dr)))


if __name__ == "__main__":
    main()
