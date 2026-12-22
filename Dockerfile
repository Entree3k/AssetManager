# Asset Manager for Docker / Unraid: the engine served to a browser by web.py.
#   docker build -t assetmanager .
#   docker run -p 8745:8745 -v ./config:/config -v /mnt/user/data:/data assetmanager

FROM node:22-alpine AS ui
WORKDIR /app
COPY app/package.json app/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY app/ ./
RUN VITE_TARGET=web npm run build

# Alpine keeps the image small: its ffmpeg is a fraction of Debian's. yt-dlp's
# JavaScript runtime is Node.js here, since Deno's builds don't run on Alpine.
FROM python:3.12-alpine
RUN apk add --no-cache ffmpeg nodejs su-exec
WORKDIR /opt/assetmanager
COPY requirements.txt .
# No keychain in a container (tokens are kept in /config/config.json), so skip keyring.
RUN grep -v '^keyring' requirements.txt > /tmp/req.txt     && pip install --no-cache-dir -r /tmp/req.txt     && rm /tmp/req.txt
COPY engine.py web.py docker/entrypoint.sh ./
COPY core/ core/
COPY --from=ui /app/dist app/dist

ENV ASSETMANAGER_DATA=/config     ASSETMANAGER_PORT=8745     XDG_CACHE_HOME=/config/cache     PUID=99 PGID=100 UMASK=002     PYTHONUNBUFFERED=1 PYTHONUTF8=1
EXPOSE 8745
VOLUME /config
ENTRYPOINT ["sh", "/opt/assetmanager/entrypoint.sh"]
