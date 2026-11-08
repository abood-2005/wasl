# The API's image. Railway builds it from this file instead of Railpack, which downloads
# its tools from GitHub on every build (and failed whenever GitHub had an outage).
# Python comes from Docker Hub and the packages from PyPI, the same versions as before.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Packages first, so a code-only change doesn't reinstall them.
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY alembic.ini ./
COPY migration ./migration
COPY backend ./backend

# Runs as an ordinary user, not root.
RUN useradd --create-home --uid 1000 app
USER app

# Railway gives the port in $PORT; 8080 when it doesn't.
CMD ["/bin/sh", "-c", "exec uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8080}"]