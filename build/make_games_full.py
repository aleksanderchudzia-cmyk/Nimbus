import re
import sys
from pathlib import Path


def parse_games(pgn_text):
    chunks = re.split(r'(?=\[Event )', pgn_text)
    games = []
    for c in chunks:
        if '[White ' not in c:
            continue
        def hdr(name):
            m = re.search(r'\[' + name + r' "([^"]*)"\]', c)
            return m.group(1) if m else ''
        parts = re.split(r'\r?\n\r?\n', c, maxsplit=1)
        body = parts[1] if len(parts) > 1 else ''
        toks = [t for t in body.split() if t]
        games.append({
            'round': hdr('Round') or str(len(games) + 1),
            'white': hdr('White'),
            'black': hdr('Black'),
            'result': hdr('Result'),
            'termination': hdr('Termination'),
            'moves': ' '.join(toks),
        })
    games.sort(key=lambda g: int(g['round']) if g['round'].isdigit() else 0)
    return games


def as_pgn(g, i):
    res = g['result'] or '*'
    moves = g['moves']
    if not re.search(r'(1-0|0-1|1/2-1/2|\*)\s*$', moves):
        moves = (moves + ' ' + res).strip()
    return (
        '[Event "Nimbus match"]\n'
        f'[Site "local"]\n'
        f'[Round "{i}"]\n'
        f'[White "{g["white"]}"]\n'
        f'[Black "{g["black"]}"]\n'
        f'[Result "{res}"]\n'
        f'[TimeControl "movetime=100ms"]\n'
        '\n'
        f'{moves}\n'
    )


def main():
    pgn = Path(sys.argv[1])
    outdir = Path(sys.argv[2])
    games = parse_games(pgn.read_text(errors='replace'))
    if not games:
        print('no games found')
        return 1
    outdir.mkdir(parents=True, exist_ok=True)

    lines = []
    for i, g in enumerate(games, 1):
        lines.append(f"# {i}: {g['white']} (W) vs {g['black']} (B)  {g['result']}  [{g['termination']}]")
        lines.append(g['moves'])
        lines.append('')
    (outdir / 'games_full.txt').write_text('\n'.join(lines), encoding='utf-8')

    esc = lambda s: s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
    rows = []
    for i, g in enumerate(games, 1):
        head = f"#{i}  {g['white']} (W) vs {g['black']} (B)  {g['result']}  [{g['termination']}]"
        rows.append(
            '<section>'
            f'<div class="h"><span>{esc(head)}</span>'
            f'<button onclick="cp(this)">Copy moves</button></div>'
            f'<pre>{esc(g["moves"])}</pre>'
            '</section>'
        )
    html = (
        '<!doctype html><meta charset="utf-8"><title>' + esc(pgn.parent.name) + '</title>'
        '<style>body{font-family:Segoe UI,Arial,sans-serif;max-width:1100px;margin:20px auto;padding:0 12px}'
        'section{border:1px solid #ccc;border-radius:6px;margin:10px 0;padding:8px 10px}'
        '.h{display:flex;justify-content:space-between;align-items:center;gap:12px;font-weight:600}'
        'button{font-size:13px;padding:4px 10px;cursor:pointer}'
        'pre{font-family:Consolas,monospace;font-size:15px;white-space:pre-wrap;margin:6px 0 0;user-select:text}'
        '</style>'
        '<script>function cp(b){const t=b.closest("section").querySelector("pre").innerText;'
        'if(navigator.clipboard){navigator.clipboard.writeText(t)}else{'
        'const ta=document.createElement("textarea");ta.value=t;document.body.appendChild(ta);'
        'ta.select();document.execCommand("copy");ta.remove()}'
        'b.textContent="Copied!";setTimeout(()=>b.textContent="Copy moves",1200)}</script>'
        + ''.join(rows)
    )
    (outdir / 'games_full.html').write_text(html, encoding='utf-8')

    pgn_blocks = [as_pgn(g, i) for i, g in enumerate(games, 1)]
    (outdir / 'games_pgn.txt').write_text('\n'.join(pgn_blocks), encoding='utf-8')
    print(f'wrote games_full.txt, games_pgn.txt and games_full.html ({len(games)} games) in {outdir}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
