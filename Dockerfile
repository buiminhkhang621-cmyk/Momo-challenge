FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    ASR_DEVICE=cpu \
    AI_MODE=offline \
    DEMO_MODE=true \
    RATE_LIMIT_ENABLED=true \
    SEED_DEMO_DATA=true

# ctranslate2 / faster-whisper CPU OpenMP runtime.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY backend /app/backend
COPY ai /app/ai
COPY sample_data /app/sample_data
COPY scripts /app/scripts

# Railway volume mounted at /data; local Docker runs may use ephemeral /data.
RUN mkdir -p /data/uploads /data/asr-cache
ENV DATABASE_PATH=/data/flowops.db \
    UPLOAD_DIR=/data/uploads \
    ASR_CACHE_DIR=/data/asr-cache

EXPOSE 8000
# One worker: SQLite and Whisper are not designed to fan out within this MVP.
# bootstrap is idempotent: existing Cases and Tasks are preserved.
CMD ["sh", "-c", "python -m backend.db.bootstrap && exec python -m uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
