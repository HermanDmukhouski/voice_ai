FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_ROOT=/app \
    AUDIO_DIR=/data/audio \
    TEMPLATES_DIR=/app/templates \
    STATIC_DIR=/app/static \
    MIGRATIONS_DIR=/app/migrations

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
COPY migrations ./migrations
COPY templates ./templates
COPY static ./static

RUN pip install --no-cache-dir .

RUN mkdir -p /data/audio

EXPOSE 8000

CMD ["uvicorn", "voice_notes.main:app", "--host", "0.0.0.0", "--port", "8000"]
