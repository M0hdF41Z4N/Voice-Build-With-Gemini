# Saathi app image: FastAPI backend + built React frontend. Build context is the repo root.
FROM node:22-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --system saathi
COPY backend/ backend/
COPY scripts/ scripts/
COPY --chown=saathi data/ data/
COPY --chown=saathi knowledge/ knowledge/
COPY --from=web /web/dist frontend/dist
USER saathi
EXPOSE 8000
CMD ["uvicorn", "backend.app:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
