#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ! -f .env ]]; then
  echo "Missing .env. Copy .env.example to .env and configure it first." >&2
  exit 1
fi
set -a
source .env
set +a
docker compose up -d --build \
  --scale classifier-worker="${CLASSIFIER_WORKERS:-50}" \
  --scale control-worker=1 \
  --scale embedding-worker="${EMBEDDING_WORKERS:-16}" \
  postgres api control-worker classifier-worker embedding-worker
echo "Taxonomy API: http://127.0.0.1:8081"
echo "PostgreSQL (optional host access): 127.0.0.1:${POSTGRES_HOST_PORT:-5433}"
