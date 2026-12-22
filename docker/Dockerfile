# syntax=docker/dockerfile:1

# The user guide of this version, as the help the web app serves under /help/
# (web/docs.py), with the version at the foot of each page (tests/test_docs.py
# checks it). Only the built pages go into the image, not Zensical.
FROM ghcr.io/astral-sh/uv:python3.13-alpine AS help
ARG APP_VERSION=dev
WORKDIR /build
COPY pyproject.toml uv.lock ./
COPY docs-site/ ./docs-site/
RUN uv sync --frozen --no-install-project --no-dev --extra docs --no-cache \
    && cd docs-site \
    && uv run --frozen --no-sync python build_help.py --strict --version "${APP_VERSION}" /build/help

FROM ghcr.io/astral-sh/uv:python3.13-alpine

ARG APP_VERSION=dev
ENV APP_VERSION=${APP_VERSION} \
    APP_ENV=production \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

# Install system dependencies:
#   bash    — the shell scripts require bash, not just sh
#   rsync   — used by backup.sh and sync_backup_to_remote.sh
#   openssh — ssh and ssh-keygen for key management and remote checks
#
# OS_UPDATES changes whenever Alpine's package index changed (the Docker workflow passes a
# hash of it), so the security fixes Alpine published since the base image was built are
# fetched again then, rather than kept from the build cache.
ARG OS_UPDATES=none
RUN echo "Alpine updates of ${OS_UPDATES}" \
    && apk upgrade --no-cache \
    && apk add --no-cache bash rsync openssh-client sshpass

# The base image's pip is not used (uv installs everything), but it carries its own copies of
# urllib3, msgpack and setuptools, which the image scan reports whenever they fall behind.
RUN python -m pip uninstall --yes pip

WORKDIR /app

# Install Python dependencies via uv (leverages layer cache)
COPY pyproject.toml uv.lock ./

# Copy application source
COPY src/ ./src/

# Copy the README for easy access in the container (optional, but can be helpful for debugging or reference)
COPY README.md ./

# The help, built in the stage above (HELP_DIR's default in config.py)
COPY --from=help /build/help/ ./help/

# Without a cache: it would stay in the image, with the build tools in it.
RUN uv sync --frozen --no-dev --no-cache


# Make the shell scripts (now part of the backup_server package) executable.
# They are already copied in via COPY src/ above.
RUN chmod +x src/backup_server/backup.sh \
             src/backup_server/delete_old_backups.sh \
             src/backup_server/sync_backup_to_remote.sh

# /data is the single mount point for all persistent state:
#   backup_config.yml, log.db, log.json, ssh keys
VOLUME ["/data"]

EXPOSE 5000

# Docker marks the container healthy while the web app answers and its scheduler runs
# (web/health.py). A late backup does not make it unhealthy: restarting would not fix it;
# monitoring tools ask /health/backups for that. busybox wget exits non-zero on a 503.
HEALTHCHECK --interval=60s --timeout=10s --start-period=30s --retries=3 \
    CMD wget -q -O /dev/null http://127.0.0.1:5000/health || exit 1

# Run the Flask app via uv so the virtualenv is activated correctly.
# Gunicorn is used in production for proper request handling.
# One worker process: the scheduler and the backup runs live in it, so a second
# worker would run every backup twice. Threads, so the progress stream (open for
# a whole run) neither blocks other requests nor trips the worker timeout; with
# the default sync worker gunicorn killed the worker after 120 s, and the
# running backup with it. progress.MAX_STREAMS keeps half the threads free of
# progress streams.
CMD ["uv", "run", "gunicorn", \
    "--bind", "0.0.0.0:5000", \
    "--workers", "1", \
    "--worker-class", "gthread", \
    "--threads", "8", \
    "--timeout", "120", \
    "web.app:create_app()"]
