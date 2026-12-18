# Build the React client and run Node and Python together on Render.
FROM node:24-bookworm-slim AS ui
WORKDIR /build/frontend
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim-bookworm
COPY --from=ui /usr/local/bin/node /usr/local/bin/node
COPY --from=ui /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm && apt-get update && apt-get install -y --no-install-recommends libstdc++6 tesseract-ocr tesseract-ocr-eng poppler-utils && rm -rf /var/lib/apt/lists/*
WORKDIR /project
COPY agent/requirements.lock ./agent/requirements.lock
RUN pip install --no-cache-dir -r agent/requirements.lock
COPY platform/package*.json ./platform/
RUN cd platform && npm ci --omit=dev --no-audit --no-fund
COPY platform/src ./platform/src
COPY agent/*.py ./agent/
COPY config ./config
COPY scripts ./scripts
COPY --from=ui /build/frontend/dist ./frontend/dist
RUN useradd --uid 10001 --create-home aido && mkdir /project/data && chown aido:aido /project/data
USER aido
ENV NODE_ENV=production DATABASE_LAYOUT=existing PORT=10000
EXPOSE 10000
CMD ["node","--env-file-if-exists=.env","scripts/start.mjs"]
