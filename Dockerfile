# syntax=docker/dockerfile:1.7
# Kitchen Order System — one image: FastAPI API + built React app + headless Chromium for PDFs.
# Build from the repository root:  docker build -t kitchen-app .

# ---------- 1. frontend build ----------
FROM node:22-bookworm-slim AS frontend
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
# VITE_API_MODE defaults to http (real server); fonts are self-hosted (frontend/.env).
RUN npm run build

# ---------- 2. runtime ----------
# Official Playwright image: Python 3.12 + Chromium + all system libraries, version-matched.
FROM mcr.microsoft.com/playwright/python:v1.49.1-noble AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
WORKDIR /app/backend

COPY backend/pyproject.toml ./
COPY backend/app ./app
COPY backend/alembic ./alembic
COPY backend/alembic.ini ./
COPY backend/seed ./seed
# The image already contains the browsers for exactly this Playwright version.
RUN pip install --no-cache-dir --upgrade "pip>=26.2" \
 && pip install --no-cache-dir "playwright==1.49.1" \
 && pip install --no-cache-dir .

COPY --from=frontend /src/frontend/dist /app/frontend/dist
COPY deploy/entrypoint.sh /app/deploy/entrypoint.sh
RUN chmod +x /app/deploy/entrypoint.sh \
 && mkdir -p /data/storage && chown -R pwuser:pwuser /data /app

USER pwuser
ENV FRONTEND_DIST=/app/frontend/dist STORAGE_DIR=/data/storage APP_ENV=production
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/ready', timeout=4).status==200 else 1)"
ENTRYPOINT ["/app/deploy/entrypoint.sh"]
