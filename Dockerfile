# Python base image — small, official
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    BUS_FLEET_ENV=sandbox \
    BUS_FLEET_DB=/data/sandbox.db \
    BUS_FLEET_SEED_DEMO=1

WORKDIR /app

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the application
COPY app ./app

# Persistent volume for the SQLite database (fly.io mounts at /data)
VOLUME /data

# Render/Fly pass PORT; fall back to 8000
ENV PORT=8000
EXPOSE 8000

# Health check — FastAPI exposes /v1/vehicles which works with empty DB
HEALTHCHECK --interval=30s --timeout=10s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/v1/vehicles')" || exit 1

CMD uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}
