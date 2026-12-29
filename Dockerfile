FROM node:22-bookworm AS node
FROM python:3.13-slim-bookworm AS development
COPY --from=node /usr/local/ /usr/local/
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY package*.json ./
RUN npm ci --ignore-scripts
COPY . .

FROM python:3.13-slim-bookworm AS production
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DJANGO_SETTINGS_MODULE=config.settings.production
WORKDIR /app
COPY requirements.production.txt .
RUN pip install --no-cache-dir -r requirements.production.txt && pip check
COPY apps/ apps/
COPY config/ config/
COPY core/ core/
COPY manage.py .
COPY scripts/start-web scripts/start-web
USER 10001:10001
CMD ["sh", "scripts/start-web"]
