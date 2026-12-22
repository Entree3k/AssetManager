# Asset Manager for Docker / Unraid: the engine served to a browser by web.py.
#   docker build -t asset-manager .
#   docker run -p 8745:8745 -v ./config:/config -v /mnt/user/data/media:/media asset-manager

FROM node:22-slim AS ui
WORKDIR /app
COPY app/package.json app/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY app/ ./
RUN VITE_TARGET=web npm run build

# yt-dlp needs a JavaScript runtime for YouTube's player challenges.
FROM denoland/deno:bin AS deno

FROM python:3.12-slim
RUN apt-get update     && apt-get install -y --no-install-recommends ffmpeg     && rm -rf /var/lib/apt/lists/*
COPY --from=deno /deno /usr/local/bin/deno
WORKDIR /opt/assetmanager
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY engine.py web.py docker/entrypoint.sh ./
COPY core/ core/
COPY --from=ui /app/dist app/dist

# No keychain in a container: tokens are kept in /config/config.json.
ENV ASSETMANAGER_DATA=/config     ASSETMANAGER_PORT=8745     XDG_CACHE_HOME=/config/cache     DENO_DIR=/config/cache/deno     PUID=99 PGID=100 UMASK=002     PYTHONUNBUFFERED=1 PYTHONUTF8=1     PYTHON_KEYRING_BACKEND=keyring.backends.fail.Keyring
EXPOSE 8745
VOLUME /config
ENTRYPOINT ["sh", "/opt/assetmanager/entrypoint.sh"]
