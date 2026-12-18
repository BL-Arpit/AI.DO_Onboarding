# Build the platform service and production web assets.
FROM node:24-bookworm-slim AS ui
WORKDIR /build/frontend
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM node:24-bookworm-slim
WORKDIR /project
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng poppler-utils && rm -rf /var/lib/apt/lists/*
COPY platform/package*.json ./platform/
RUN cd platform && npm ci --omit=dev --no-audit --no-fund
COPY platform/src ./platform/src
COPY config ./config
COPY scripts ./scripts
COPY --from=ui /build/frontend/dist ./frontend/dist
RUN useradd --uid 10001 --create-home aido && mkdir -p /project/data && chown -R aido:aido /project/data
USER aido
ENV NODE_ENV=production
EXPOSE 3000
CMD ["node","platform/src/server.js"]
