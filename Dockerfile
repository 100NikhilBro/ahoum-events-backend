FROM node:22-bookworm AS node
FROM python:3.13-slim-bookworm
COPY --from=node /usr/local/ /usr/local/
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY package*.json ./
RUN npm ci --ignore-scripts
COPY . .
