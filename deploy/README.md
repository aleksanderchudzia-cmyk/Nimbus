# Nimbus Bot — deploy 24/7 na VPS (Docker)

Pakiet stawia w jednym kontenerze:
- **lichess-bot** dla konta `NimbusPL` (auto-restart, matchmaking rated, książka otwarć Nimbusa),
- **datagen NNUE** w pętli (nice, pauzuje się automatycznie, gdy bot gra partię),
- **auto-trening NNUE** (co próg pozycji: trening → benchmark SPRT vs champion → promocja tylko jeśli lepszy),
- **auto-update silnika**: co 10 min `git pull` z GitHub, build, smoke test, podmiana championa + restart bota, rollback przy błędzie.

## Wymagania
- VPS z Ubuntu 24.04 (np. Hetzner CX22 / OVH / DigitalOcean), 2+ vCPU, 4 GB RAM, 40 GB dysku (datagen + sieci).
- Docker + compose plugin.

## Instalacja (na VPS)
```bash
# 1. Docker (Ubuntu)
curl -fsSL https://get.docker.com | sh
# 2. Skopiuj katalog nimbus-deploy na VPS (scp/rsync) i wejdź do niego
cd nimbus-deploy
cp .env.example .env
nano .env          # wpisz LICHESS_TOKEN=lip_...
docker compose up -d --build
docker compose logs -f nimbus
```

## Sprawdzenie
```bash
docker exec -it nimbus-bot tail -n 30 /app/nimbus-team/logs/bot.log
docker exec -it nimbus-bot cat /app/nimbus-team/logs/bot_supervisor.log
docker exec -it nimbus-bot tail -n 5 /app/nimbus-team/logs/datagen.log
docker exec -it nimbus-bot tail -n 20 /app/nimbus-team/logs/train.log
```
Na Lichessie konto `NimbusPL` powinno być online, a po ~10 min od startu pojawią się automatyczne wyzwania (matchmaking).

## Jak działa auto-update
Co `GIT_PULL_INTERVAL` (600 s) kontener sprawdza `origin/main` repo `aleksanderchudzia-cmyk/Nimbus`.
Nowy commit → `sh build.sh` → smoke test UCI → podmiana `/app/nimbus-team/champion/nimbus.exe` → restart bota.
Build/test nie przejdzie → kod wraca (`git reset --hard`) a champion zostaje stary. Log: `logs/update.log`.

## NNUE (automatycznie)
- Datagen: `logs/datagen.log`, dane w `/app/nimbus-team/data/nnue_train.txt`.
  Po przekroczeniu `DATAGEN_MAX_MB` stary plik leci do `.gz` (archiwum 14 dni).
- Trening startuje, gdy linii ≥ próg (`nnue_next_lines`, start `NNUE_TRAIN_AT_LINES`, potem +100k).
  Wynik: `/app/nimbus-team/nets/cand.nnue` + checkpoint `.float.npz` (wznawianie).
- Benchmark: `tools/fishtest.py` paired, SPRT H1=+12 Elo, NNUE vs klasyczna eval.
  Jeśli H1 → promocja na `nets/champion.nnue` i restart bota z `UseNNUE=true`.
  Jeśli nie → champion bez zmian. Log: `logs/nnue_bench.log`, raporty w `experiments/`.

## Dane / wolumeny
- `nimbus-data` → `/app/nimbus-team` (champion, dane, sieci, logi, eksperymenty).
- `nimbus-games` → `/app/bot-games` (PGN partii).
Backup: `docker run --rm -v nimbus-data:/data -v $PWD:/backup alpine tar czf /backup/nimbus-data.tgz -C /data .`

## Zmiana parametrów
Edytuj `.env` → `docker compose up -d` (bez `--build`).

## Uwagi
- Bot Lichess ma limit **100 partii rated/dzień z innymi botami**; matchmaking co 10 min = max 144/dzień, więc lichess-bot sam ogranicza.
- Dwa boty na tym samym tokenie naraz = konflikt; przed startem VPS upewnij się, że żaden inny proces nie używa tokena `NimbusPL`.
- Token Lichess jest tylko w `.env` na VPS (i w `/app/nimbus-team/secrets/`, chmod 600) — nie commituj `.env`.
- Chcesz zmiany kodu z AI (Qoder) — commit/push do `main`, VPS sam się zaktualizuje.
