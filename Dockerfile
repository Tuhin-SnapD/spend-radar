FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000

WORKDIR /app

# Install runtime web dependencies
RUN pip install --no-cache-dir "fastapi>=0.115" "uvicorn>=0.30"

# Copy application code, config, raw data, and prebuilt dashboard
COPY pyproject.toml config/ config/
COPY src/ src/
COPY data/raw/ data/raw/
COPY data/processed/ data/processed/
COPY dashboard/ dashboard/

# Non-root runtime user
RUN useradd --create-home --shell /bin/bash appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.getenv(\"PORT\", \"8000\")}/healthz', timeout=3)" || exit 1

CMD ["sh", "-c", "uvicorn src.api:app --host 0.0.0.0 --port ${PORT:-8000}"]
