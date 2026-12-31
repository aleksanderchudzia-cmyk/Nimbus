#!/usr/bin/env python3
"""Generate lichess-bot runtime config for Nimbus from the upstream default."""
import os, sys, yaml, tempfile

BASE = os.environ.get("BASE_DIR", "/app")
TEAM = os.environ.get("TEAM_DIR", os.path.join(BASE, "nimbus-team"))
NB = os.path.join(BASE, "Nimbus")
LB = os.path.join(BASE, "lichess-bot")

token_file = os.path.join(TEAM, "secrets", "lichess_token.txt")
token = ""
if os.path.exists(token_file):
    token = open(token_file).read().strip()

c = yaml.safe_load(open(os.path.join(LB, "config.yml.default")))
c["token"] = token or "PUT_TOKEN_HERE"
c["url"] = "https://lichess.org/"

eng = c["engine"]
eng["dir"] = os.path.join(TEAM, "champion")
eng["name"] = "nimbus.exe"
eng["working_dir"] = NB
eng["protocol"] = "uci"
eng["ponder"] = True
uci = {
    "Move Overhead": 100,
    "Threads": int(os.environ.get("ENGINE_THREADS", "2")),
    "Hash": int(os.environ.get("ENGINE_HASH_MB", "256")),
    "OwnBook": True,
    "BookFile": os.path.join(NB, "books", "nimbus_book.txt"),
    "BookMaxPly": 24,
    "Ponder": True,
}
net = os.path.join(TEAM, "nets", "champion.nnue")
if os.path.exists(net):
    uci["UseNNUE"] = True
    uci["EvalFile"] = net
else:
    uci["UseNNUE"] = False
eng["uci_options"] = uci
eng["draw_or_resign"]["offer_draw_enabled"] = False
eng["draw_or_resign"]["resign_enabled"] = False

ch = c["challenge"]
ch["concurrency"] = 1
ch["accept_bot"] = True
ch["only_bot"] = False
ch["max_increment"] = 20
ch["max_base"] = 1800
ch["time_controls"] = ["bullet", "blitz", "rapid", "classical"]
ch["modes"] = ["casual", "rated"]

c["greeting"]["hello"] = "Hi! I'm Nimbus, a chess engine. Good luck!"
c["greeting"]["goodbye"] = "Good game!"
c["greeting"]["hello_spectators"] = "Hi! I'm Nimbus. Enjoy the game!"
c["greeting"]["goodbye_spectators"] = "Thanks for watching!"

mm = c["matchmaking"]
mm["allow_matchmaking"] = True
mm["challenge_timeout"] = 10
mm["challenge_initial_time"] = [60, 180, 300]
mm["challenge_increment"] = [0, 1, 2]
mm["challenge_mode"] = "rated"
mm["opponent_rating_difference"] = 300

c["pgn_directory"] = os.path.join(BASE, "bot-games")
c["quit_after_all_games_finish"] = True

out = os.path.join(TEAM, "lichess-bot.runtime.yml")
tmp = out + ".tmp"
with open(tmp, "w") as fh:
    yaml.safe_dump(c, fh, sort_keys=False, allow_unicode=True)
os.chmod(tmp, 0o600)
os.replace(tmp, out)
print(f"wrote {out} (token={'yes' if token else 'NO'}, nnue={'yes' if os.path.exists(net) else 'no'})")
