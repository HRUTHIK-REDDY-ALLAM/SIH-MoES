# Varsha in one image: website, API, daily forecast, messages.
#   docker build -t varsha .
#   docker run -p 8000:8000 -v varsha-data:/data varsha
# The first forecast is ready about two minutes after the first start.

# --- 1. The website, as plain files ---
FROM node:22-slim AS site
WORKDIR /site
ENV NEXT_TELEMETRY_DISABLED=1
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
# Address of the finished site, for previews of shared links
ARG VARSHA_PUBLIC_URL=http://localhost:8000
RUN NEXT_PUBLIC_SITE_URL="$VARSHA_PUBLIC_URL" npm run build

# --- 2. The server ---
FROM python:3.12-slim
# LightGBM needs the OpenMP library
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY config/ config/
COPY artifacts/ artifacts/
COPY data/ data/
COPY models/ models/
COPY impact/ impact/
COPY backend/ backend/
COPY deploy/ deploy/
COPY --from=site /site/out frontend/out
RUN python -m compileall -q backend data impact models && useradd --system --user-group varsha
ENV PYTHONUNBUFFERED=1 VARSHA_RUNTIME_DIR=/data VARSHA_CACHE_DIR=/tmp/varsha
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=1m --timeout=10s --start-period=30s \
  CMD python -c "import os, urllib.request as u; u.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\") or 8000}/api/config', timeout=8)"
ENTRYPOINT ["sh", "deploy/start.sh"]
