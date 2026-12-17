# syntax=docker/dockerfile:1

# ---------------------------------------------------------------- interface
FROM node:22-slim AS web
WORKDIR /src
COPY web/package.json web/package-lock.json ./web/
RUN --mount=type=cache,target=/root/.npm cd web && npm ci
COPY web ./web
RUN cd web && npm run build

# ------------------------------------------------------------------ runtime
FROM python:3.12-slim-trixie AS runtime

ENV PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DATA_DIR=/data \
    DB_PATH=/data/pehi.sqlite \
    HF_HOME=/data/huggingface \
    FONT_FAMILY="Liberation Sans"

# ffmpeg 7 (Debian trixie) avec libass, plus des polices pour les sous-titres.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ffmpeg \
        ca-certificates \
        libglib2.0-0 \
        libgl1 \
        libegl1 \
        libfontconfig1 \
        fonts-liberation \
        fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md LICENSE THIRD_PARTY_NOTICES.md ./
COPY src ./src
COPY --from=web /src/web/dist ./src/pehi/web
RUN pip install --no-cache-dir .

# Les médias, la base et le modèle Whisper restent hors du conteneur.
RUN useradd --create-home --uid 1000 pehi \
    && mkdir -p /data \
    && chown -R pehi:pehi /data
USER pehi

VOLUME ["/data"]
EXPOSE 8720

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8720/api/health', timeout=3)"

CMD ["pehi", "serve", "--host", "0.0.0.0"]
