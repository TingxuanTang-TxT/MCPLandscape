#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose run --rm api taxonomy-platform status --run "${1:-latest}" --watch
