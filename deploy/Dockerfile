FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive \
    BASE_DIR=/app \
    PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates git g++ make python3 python3-pip stockfish curl procps \
 && rm -rf /var/lib/apt/lists/* \
 && ln -sf /usr/games/stockfish /usr/local/bin/stockfish

WORKDIR /app

# Engine + lichess-bot (public repos)
ARG NIMBUS_REPO=https://github.com/aleksanderchudzia-cmyk/Nimbus.git
ARG LICHESS_BOT_REPO=https://github.com/lichess-bot-devs/lichess-bot.git
RUN git clone --depth 1 "$NIMBUS_REPO" /app/Nimbus \
 && git clone --depth 1 "$LICHESS_BOT_REPO" /app/lichess-bot \
 && pip3 install --break-system-packages -q -r /app/lichess-bot/requirements.txt

COPY scripts /app/scripts
COPY config /app/config
RUN chmod +x /app/scripts/*.sh

# Build engine
RUN cd /app/Nimbus && sh build.sh

# Team dirs + initial champion
RUN mkdir -p /app/nimbus-team/champion /app/nimbus-team/challenger /app/nimbus-team/data \
      /app/nimbus-team/experiments /app/nimbus-team/logs /app/nimbus-team/secrets \
      /app/nimbus-team/nets /app/nimbus-team/lock /app/bot-games \
 && cp /app/Nimbus/build/nimbus.exe /app/nimbus-team/champion/nimbus.exe \
 && cp /app/Nimbus/build/nimbus.exe /app/nimbus-team/challenger/nimbus.exe

ENTRYPOINT ["/app/scripts/entrypoint.sh"]
