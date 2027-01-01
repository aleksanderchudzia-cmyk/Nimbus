# Nimbus — deploy 24/7 na VPS (Docker)

Jeden kontener, który bez usypiania robi:
- **datagen NNUE** w pętli (domyślnie depth 10, 200 gier/chunk, 4 workery Stockfisha),
- **auto-trening NNUE**: po przekroczeniu progu linii → trening → benchmark SPRT vs PeSTO → promocja tylko przy `H1 accepted (A stronger)` → eksport do `exports/`,
- **auto-update silnika**: co 10 min `git pull` z GitHub (promocje agentów / nowy kod), build, smoke test, podmiana championa, rollback przy błędzie,
- **bot Lichess** — **WYŁĄCZONY domyślnie** (`BOT_ENABLED=0`); włącza się jednym wpisem w `.env`.

## Wymagania
- VPS Ubuntu 24.04: **4 vCPU, 8 GB RAM, 60 GB dysku** (przy 2 vCPU ustaw `DATAGEN_LABEL_WORKERS=2`, `DATAGEN_GAMES=100`; trening NNUE na 2 rdzeniach będzie wolny).
- Docker + docker compose plugin.
- Dysk: dane rosną ~25 MB / 100 tys. linii (8 mln linii ≈ 500 MB, plus archiwa .gz przy rotacji).

## Instalacja (na VPS)
```bash
curl -fsSL https://get.docker.com | sh
# skopiuj katalog nimbus-deploy na VPS (scp/rsync), wejdź do niego:
cd nimbus-deploy
cp .env.example .env
# edytuj .env: BOT_ENABLED=0 zostaw, dopisz LICHESS_TOKEN gdy bot ma grać
docker compose up -d --build
docker compose logs -f nimbus
```
W paczce jest też `data-seed/nnue_train.txt.gz` (~420 tys. linii z chmury Qoder, depth 10) — przy pierwszym starcie jest rozpakowywany do `/app/nimbus-team/data/nnue_train.txt`, więc VPS startuje z gotowym zbiorem.

## Sprawdzenie
```bash
docker exec -it nimbus-bot tail -n 5  /app/nimbus-team/logs/datagen.log
docker exec -it nimbus-bot tail -n 20 /app/nimbus-team/logs/train.log
docker exec -it nimbus-bot tail -n 20 /app/nimbus-team/logs/update.log
docker exec -it nimbus-bot tail -n 20 /app/nimbus-team/logs/bot_supervisor.log
docker exec -it nimbus-bot sh -c 'wc -l /app/nimbus-team/data/nnue_train.txt'
```
Na Lichessie konto pojawi się online dopiero po `BOT_ENABLED=1` i `docker compose up -d`.

## Włączenie bota (później)
```bash
# w .env: BOT_ENABLED=1, LICHESS_TOKEN=lip_...
docker compose up -d
# wyłączenie: BOT_ENABLED=0 i znowu docker compose up -d
```
Bot sam pauzuje datagen na czas partii (`scripts/game_watch.sh`).

## NNUE (automatycznie)
- Datagen: `logs/datagen.log`, dane `/app/nimbus-team/data/nnue_train.txt`; po `DATAGEN_MAX_MB` stary plik leci do `archive_*.txt.gz`.
- Trening startuje od `NNUE_TRAIN_AT_LINES` (domyślnie 4 mln), potem co `NNUE_TRAIN_STEP` (2 mln nowych linii).
  Wynik: `nets/cand.nnue` + checkpoint `cand.nnue.float.npz` (wznawianie).
- Benchmark: `tools/fishtest.py` paired 100 gier, SPRT H0 0 / H1 +10, NNUE vs PeSTO.
  H1 → promocja na `nets/champion.nnue` + eksport do `exports/nimbus-export-*.zip`; inaczej champion bez zmian.
- Ładowanie sieci: `setoption name UseNNUE value true`, `setoption name EvalFile value nets/nimbus.nnue`.

## Auto-update z GitHub
Co `GIT_PULL_INTERVAL` (600 s) sprawdza `origin/main` repo `aleksanderchudzia-cmyk/Nimbus`.
- zmiany tylko w docs/agents → `git pull` bez rebuilda.
- zmiany w `src/ books/ params/ tools/` → `sh build.sh` + smoke test → podmiana `champion/nimbus.exe`; błąd → `git reset --hard` i stary champion.

## Dane / wolumeny
- `nimbus-data` → `/app/nimbus-team` (champion, dane, sieci, logi, eksperymenty, exports).
- `nimbus-games` → `/app/bot-games` (PGN partii).
Backup: `docker run --rm -v nimbus-data:/data -v $PWD:/backup alpine tar czf /backup/nimbus-data.tgz -C /data .`

## Uwagi
- Token Lichess trzymaj tylko w `.env` na VPS (skrypt dodatkowo zapisuje go do `secrets/lichess_token.txt`, chmod 600).
- Dwa boty na tym samym tokenie naraz = konflikt.
- Zmiany kodu z AI (Qoder) lądują na `main` → VPS sam się zaktualizuje.
