FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DELTAEVAL_DB_PATH=/data/deltaeval.db

WORKDIR /app

COPY pyproject.toml README.md LICENSE ./
COPY src ./src

RUN python -m pip install --upgrade pip \
    && python -m pip install --no-cache-dir ".[api]" \
    && addgroup --system deltaeval \
    && adduser --system --ingroup deltaeval --home /app --no-create-home deltaeval

RUN mkdir -p /data \
    && chown -R deltaeval:deltaeval /data
VOLUME ["/data"]

USER deltaeval

EXPOSE 8000

CMD ["uvicorn", "deltaeval.api.asgi:app", "--host", "0.0.0.0", "--port", "8000"]
