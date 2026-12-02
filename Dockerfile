FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/backend \
    PORT=7860

# libgomp1 is required by LightGBM on Linux
RUN apt-get update && \
    apt-get install -y --no-install-recommends libgomp1 && \
    rm -rf /var/lib/apt/lists/*

# Non-root user (UID 1000 is required by Hugging Face Spaces)
RUN useradd -m -u 1000 user

WORKDIR /app

COPY requirements-prod.txt ./
RUN pip install --no-cache-dir -r requirements-prod.txt

COPY --chown=user:user backend ./backend
COPY --chown=user:user frontend ./frontend
COPY --chown=user:user artifacts ./artifacts
COPY --chown=user:user run.py ./run.py

USER user

EXPOSE 7860

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"7860\")}/api/v1/health', timeout=3)" || exit 1

CMD ["sh", "-c", "exec uvicorn citypulse.api:app --app-dir backend --host 0.0.0.0 --port ${PORT:-7860}"]
