#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
set -a
source .env
set +a
stamp="$(date +%Y%m%d-%H%M%S)"
mkdir -p backups
docker compose exec -T postgres pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc > "backups/postgres-${stamp}.dump"
tar -czf "backups/exports-${stamp}.tar.gz" exports config.example.json
echo "Backup written under $(pwd)/backups"
