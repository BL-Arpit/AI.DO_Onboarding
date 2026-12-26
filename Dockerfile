# Node compiles React only. The deployed image runs Python and OCR utilities.
FROM node:24-bookworm-slim AS ui
WORKDIR /ui
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim-bookworm
WORKDIR /project
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=10000 DATABASE_LAYOUT=existing
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr poppler-utils && rm -rf /var/lib/apt/lists/*
COPY agent/requirements.lock ./agent/
RUN pip install --no-cache-dir -r agent/requirements.lock
COPY agent/*.py ./agent/
COPY agent/aido ./agent/aido
COPY agent/migrations ./agent/migrations
COPY config/ ./config/
COPY --from=ui /ui/dist ./frontend/dist
RUN useradd --uid 10001 --create-home aido
USER aido
EXPOSE 10000
CMD ["sh","-c","python agent/migrate.py && exec python -m uvicorn main:app --app-dir agent --host 0.0.0.0 --port ${PORT:-10000} --proxy-headers --no-access-log"]
