# One image, one process: uvicorn serves the built frontend and /api under a single origin.
# Multi-stage so the Node toolchain never ships in the runtime image.
#
# Base images are pinned by digest. A floating tag silently re-resolves whenever upstream
# rebuilds it, so the exact image this repository was verified against would drift with no
# commit to show for it. Bump the digest and the comment together, then let CI rebuild.

# node:22-alpine - Node 22 on Alpine 3.24. Resolved 2026-09-18.
FROM node:22-alpine@sha256:b6f26b36c8ff49624cfdac716b8ea1138d606df02586a77d364bb5536a634f85 AS web
WORKDIR /web
COPY package.json package-lock.json ./
RUN npm ci
# Copy everything rather than an enumerated list: a new config file must not
# silently break the build stage.
COPY . .
RUN npm run build


# python:3.12-slim - Python 3.12 on Debian trixie-slim. Resolved 2026-09-18.
FROM python:3.14-slim@sha256:cad9a2c871761c413caa6fdd6441c783451e740a48aaeba60ae62a8b53525ef6 AS runtime
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    BRANCHVERSE_DB_PATH=/app/data/branchverse.db \
    BRANCHVERSE_STATIC_DIR=/app/dist \
    BRANCHVERSE_COOKIE_SECURE=1 \
    BRANCHVERSE_DOCS_ENABLED=0 \
    BRANCHVERSE_TRUST_PROXY=1 \
    PORT=8000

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
#
# The directory is created and owned here, and deliberately without a VOLUME instruction.
# An image-level VOLUME buys nothing this does not: docker-compose.yml declares the named
# volume explicitly, and a platform mounts its own. What it does cost is a silent anonymous
# volume on a bare `docker run`, and Railway rejects a Dockerfile containing it outright
# ("Dockerfile failed validation") - a compatibility failure in exchange for nothing.
RUN mkdir -p /app/data && chown -R 10001:10001 /app
USER 10001:10001

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import os, sys, urllib.request; port = os.environ.get('PORT', '8000'); sys.exit(0 if urllib.request.urlopen(f'http://127.0.0.1:{port}/health', timeout=2).status == 200 else 1)"]

# --workers 1 is deliberate: SQLite serializes writers, so extra processes would trade
# concurrency for "database is locked" errors. See docs/deployment.md.
#
# The port follows $PORT, which defaults to 8000 above rather than being hardcoded here.
# Railway injects PORT and *uses its value for health checks*, so an image that always binds
# 8000 regardless is probed on a port nothing is listening to: the application starts
# perfectly, logs that it is running, and the deployment still fails its healthcheck with no
# request ever reaching the app. Shell form is required for the variable to expand.
CMD ["sh", "-c", "exec python -m uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
