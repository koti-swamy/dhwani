FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build
# The licences of what goes from here into the final image: Node.js and the packages inside the web app
RUN mkdir /licenses && cp /usr/local/LICENSE /licenses/node.txt \
    && for dir in $(npm ls --omit=dev --all --parseable | tail -n +2) node_modules/workbox-core node_modules/vite-plugin-pwa; do \
        cp "$dir/LICENSE" "/licenses/web-$(basename "$dir").txt" || exit 1; \
    done

FROM python:3.13-slim
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg openssl tini libstdc++6 \
    && rm -rf /var/lib/apt/lists/*
# yt-dlp needs a JavaScript runtime
COPY --from=web /usr/local/bin/node /usr/local/bin/node

WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
# GPU=1 adds the NVIDIA libraries that Whisper needs (docker-compose.gpu.yml sets it)
ARG GPU=0
RUN if [ "$GPU" = 1 ]; then pip install --no-cache-dir nvidia-cublas-cu12 "nvidia-cudnn-cu12==9.*"; fi
# INDIC=1 adds what the models for lyrics in Indian languages need, about 7 GB (docker-compose.gpu.yml sets it if there is an HF_TOKEN).
# The models themselves are downloaded into the data volume by each user, who must accept their terms
ARG INDIC=
COPY docker/requirements-lyrics.txt docker/
RUN if [ "$INDIC" = 1 ]; then \
        pip install --no-cache-dir torch==2.14.1 torchaudio==2.11.0 --index-url https://download.pytorch.org/whl/cu126 \
        && pip install --no-cache-dir -r docker/requirements-lyrics.txt \
        && ln -s /usr/local/bin/python lyrics-python; \
    fi

COPY backend/ backend/
COPY docker/ docker/
COPY covers/ covers/
COPY --from=web /web/dist frontend/dist
COPY --from=web /licenses licenses
COPY LICENSE licenses/dhwani.txt
COPY docker/NOTICE.txt licenses/NOTICE.txt
RUN mkdir -p /data /songs && ln -s /data/certs certs

ENV PYTHONUNBUFFERED=1 \
    DHWANI_SONGS_DIR=/songs \
    DHWANI_DB=/data/dhwani.db \
    DHWANI_DATA_DIR=/data \
    DHWANI_INDIC_DIR=/data/indic \
    DHWANI_INDIC_PYTHON=/app/lyrics-python \
    HF_HOME=/data/models \
    WHISPER_MODEL=small \
    LD_LIBRARY_PATH=/usr/local/lib/python3.13/site-packages/nvidia/cublas/lib:/usr/local/lib/python3.13/site-packages/nvidia/cudnn/lib

EXPOSE 8000 8443
VOLUME ["/data", "/songs"]
WORKDIR /app/backend
STOPSIGNAL SIGINT
HEALTHCHECK --interval=30s --timeout=12s --start-period=60s \
    CMD ["python", "-c", "import serve, sys; sys.exit(not serve.answers('http://127.0.0.1:8000/api/health'))"]
ENTRYPOINT ["tini", "-g", "--", "python", "/app/docker/server.py"]
