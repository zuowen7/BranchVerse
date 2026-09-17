# One image, one process: uvicorn serves the built frontend and /api under a single origin.
# Multi-stage so the Node toolchain never ships in the runtime image.

FROM node:22-alpine AS web
WORKDIR /web
COPY package.json package-lock.json ./
RUN npm ci
# Copy everything rather than an enumerated list: a new config file must not
# silently break the build stage.
COPY . .
RUN npm run build


FROM python:3.12-slim AS runtime
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    BRANCHVERSE_DB_PATH=/app/data/branchverse.db \
    BRANCHVERSE_STATIC_DIR=/app/dist \
    BRANCHVERSE_COOKIE_SECURE=1 \
    BRANCHVERSE_DOCS_ENABLED=0 \
    BRANCHVERSE_TRUST_PROXY=1

# BRANCHVERSE_SESSION_SECRET is deliberately absent. It must arrive at runtime, and
# startup fails if HTTPS is combined with the built-in placeholder secret.
#
# BRANCHVERSE_DOCS_ENABLED=0 is required, not optional: startup also fails on an HTTPS
# deployment that still publishes Swagger and OpenAPI.
# BRANCHVERSE_TRUST_PROXY=1 matches the topology this image ships for — exactly one
# reverse proxy (Caddy, or the platform's edge) in front, which appends X-Forwarded-For.
# It must be turned off if the container is ever exposed directly.

WORKDIR /app
COPY server/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY server/app ./app
COPY --from=web /web/dist ./dist

# A numeric UID avoids depending on useradd being present in the slim base image.
# Docker copies the image's ownership into a fresh named volume, so /app/data stays
# writable by this user without the process ever running as root.
RUN mkdir -p /app/data && chown -R 10001:10001 /app
USER 10001:10001

VOLUME ["/app/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).status == 200 else 1)"]

# --workers 1 is deliberate. SQLite serializes writers, so extra processes would
# trade concurrency for "database is locked" errors. See docs/deployment.md.
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
