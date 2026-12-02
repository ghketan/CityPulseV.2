FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/backend \
    PORT=10000 \
    OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1 \
    MKL_NUM_THREADS=1 \
    NUMBA_CACHE_DIR=/tmp/numba_cache

# libgomp1 is required by LightGBM on Linux
RUN apt-get update && \
    apt-get install -y --no-install-recommends libgomp1 && \
    rm -rf /var/lib/apt/lists/*

RUN useradd -m -u 1000 appuser

WORKDIR /app

COPY requirements-prod.txt ./
RUN pip install --no-cache-dir --prefer-binary -r requirements-prod.txt

COPY --chown=appuser:appuser backend ./backend
COPY --chown=appuser:appuser frontend ./frontend
COPY --chown=appuser:appuser artifacts ./artifacts
COPY --chown=appuser:appuser run.py ./run.py

USER appuser

# Refit crash severity bundle natively on Linux if cross-OS sklearn tree pickle ABI differs,
# then verify both joblib models load cleanly before finalizing the image.
RUN python -m citypulse.train_crash --refit-only --download-if-missing && \
    python -c "import joblib; t=joblib.load('artifacts/traffic_model.joblib'); c=joblib.load('artifacts/severity_model.joblib'); assert t and c; print('Verified traffic + crash models on Linux')"

EXPOSE 10000

CMD ["sh", "-c", "exec uvicorn citypulse.api:app --app-dir backend --host 0.0.0.0 --port ${PORT:-10000} --workers 1"]
