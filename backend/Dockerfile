# Production-inspired Dockerfile for Nexus AI FastAPI Backend and Celery Worker
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Install minimal runtime OS dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    libpq5 \
    && rm -rf /var/lib/apt/lists/*

# Install pinned Python dependencies
COPY requirements.lock ./
RUN pip install --no-cache-dir -r requirements.lock

# Copy application source and migrations
COPY alembic.ini ./
COPY alembic ./alembic
COPY app ./app

# Create non-root user with writable home/cache and uploads directories
ENV HOME=/home/nexus \
    XDG_CACHE_HOME=/home/nexus/.cache

RUN addgroup --system --gid 1001 nexus \
    && adduser --system --uid 1001 --ingroup nexus --home /home/nexus nexus \
    && mkdir -p /app/uploads /home/nexus/.cache \
    && chown -R nexus:nexus /app /home/nexus

USER nexus

# Pre-cache ChromaDB local ONNX embedding model so first document ingestion/query is instant
RUN python -c "from chromadb.utils.embedding_functions import DefaultEmbeddingFunction; DefaultEmbeddingFunction()(['warmup'])"

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
