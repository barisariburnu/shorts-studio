# syntax=docker/dockerfile:1
FROM python:3.13-slim-trixie AS cleaner
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN install -d -m 700 -o 1000 -g 1000 /receipts
COPY engine/__init__.py engine/postiz_gc.py /app/engine/
RUN chmod -R a+rX /app/engine
CMD ["python3","-m","engine.postiz_gc"]

FROM debian:trixie-slim AS cinema
WORKDIR /src
RUN apt-get update && apt-get install --no-install-recommends -y g++ libembree4-4 libgomp1 \
    && rm -rf /var/lib/apt/lists/*
COPY renderer/cinema/ ./
RUN sh build.sh /out

FROM node:24-trixie-slim AS worker
COPY --from=cinema /out/ /opt/shorts-cinema/
ENV CINEMA_BIN=/opt/shorts-cinema
ENV DEBIAN_FRONTEND=noninteractive PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    HOME=/home/node CODEX_HOME=/home/node/.codex XDG_CACHE_HOME=/tmp/cache TZ=UTC
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 python-is-python3 ffmpeg ca-certificates git tar libfontconfig1 tzdata ripgrep libembree4-4 libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && install -d -m 700 -o node -g node /app/var /home/node/.codex /receipts /render/matchday-arcade /render/returnreplay \
    && HOME=/root npm install -g --no-audit --no-fund --include=optional @openai/codex@0.175.0 \
    && HOME=/root npm cache clean --force
COPY package.json ./
RUN HOME=/root npm install --ignore-scripts --omit=dev --include=optional --no-audit --no-fund \
    && HOME=/root npm cache clean --force
COPY studio.py ./
COPY assets/ ./assets/
COPY channels/ ./channels/
COPY engine/ ./engine/
COPY renderer/ ./renderer/
COPY tests/ ./tests/
COPY tools/replay_matchday.py ./tools/
RUN chmod -R a+rX /app/assets /app/channels /app/engine /app/renderer /app/tests \
    && chmod 644 /app/package.json /app/studio.py /app/tools/replay_matchday.py
USER node
RUN mkdir -p /tmp/check-codex && CODEX_HOME=/tmp/check-codex codex --version && python -c "from engine import core,editor;core.preflight();from engine import cinema;cinema.preflight('ant');cinema.preflight('tree');print(editor.inventory())" \
    && python -m unittest discover -q && node --test renderer/test.cjs renderer/test-faith.cjs renderer/test-ayet.cjs \
    && find /home/node/.codex /app/var /render/matchday-arcade /render/returnreplay -mindepth 1 -delete
ENV STUDIO_SERVER=1 STUDIO_LIVE=false
CMD ["python","-m","engine.worker"]

FROM worker AS data-renderer
USER root
COPY brand-assets/matchday-arcade/watermark.png /app/brand-assets/matchday-arcade/
COPY brand-assets/returnreplay/logo.png /app/brand-assets/returnreplay/
RUN apt-get update && apt-get install -y --no-install-recommends \
    mono-mcs mono-runtime libmono-system-drawing4.0-cil libgdiplus fonts-liberation fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/* \
    && mcs -define:STUDIO_LINUX -r:System.Drawing -out:/app/renderer/LegacyRender.exe \
       /app/renderer/LegacyRender.cs /app/renderer/matchday-arcade/*.cs \
       /app/renderer/returnreplay/ComparisonVideo.cs
USER node
