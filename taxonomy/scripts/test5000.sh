#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
INPUT_FILE="$PROJECT_DIR/../taxonomy_inputs/test5000.jsonl"
RUN_NAME="test5000"
OUTPUT_DIR="/exports/test5000"

# These values isolate the smoke test from the production Compose project,
# PostgreSQL volume, and host-side database port.
export COMPOSE_PROJECT_NAME="${TEST_COMPOSE_PROJECT:-mcp_taxonomy_test}"
export POSTGRES_HOST_PORT="${TEST_POSTGRES_HOST_PORT:-5434}"

cd "$PROJECT_DIR"

mode="${1:-run}"
case "$mode" in
  run)
    if [[ ! -f "$INPUT_FILE" ]]; then
      echo "Missing test input: $INPUT_FILE" >&2
      exit 1
    fi

    # Prevent workers from claiming jobs while the isolated test database is
    # replaced and re-imported.
    docker compose stop control-worker classifier-worker embedding-worker api >/dev/null 2>&1 || true
    docker compose up -d --wait postgres
    docker compose build api
    docker compose run --rm \
      --volume "$INPUT_FILE:/imports/test5000.jsonl:ro" \
      api taxonomy-platform validate-inputs \
      /imports/test5000.jsonl --stable-seconds "${INPUT_STABLE_SECONDS:-5}"
    docker compose run --rm \
      --volume "$INPUT_FILE:/imports/test5000.jsonl:ro" \
      api taxonomy-platform bootstrap \
      --name "$RUN_NAME" --replace \
      --chunk-size "${INGEST_CHUNK_SIZE:-500}" \
      /imports/test5000.jsonl
    docker compose up -d --build \
    --scale control-worker=1 \
    --scale classifier-worker="${TEST_CLASSIFIER_WORKERS:-50}" \
    --scale embedding-worker="${TEST_EMBEDDING_WORKERS:-16}" \
      postgres control-worker classifier-worker embedding-worker
    echo "Test run created: $RUN_NAME"
    echo "Watch it with: ./scripts/test5000.sh status"
    ;;
  rerun)
    # Replace only taxonomy construction state. Imported tools, excluded input
    # records, and completed embeddings remain in the isolated test database.
    docker compose stop control-worker classifier-worker embedding-worker api >/dev/null 2>&1 || true
    docker compose up -d --wait postgres
    docker compose build api
    docker compose run --rm api \
      taxonomy-platform rerun-taxonomy --name "$RUN_NAME"
    docker compose up -d --build \
    --scale control-worker=1 \
    --scale classifier-worker="${TEST_CLASSIFIER_WORKERS:-50}" \
    --scale embedding-worker="${TEST_EMBEDDING_WORKERS:-16}" \
      postgres control-worker classifier-worker embedding-worker
    echo "Test taxonomy recreated without deleting tools or embeddings: $RUN_NAME"
    echo "Watch it with: ./scripts/test5000.sh status"
    ;;
  resume)
    # Continue a failed/interrupted taxonomy run in place. Completed jobs,
    # nodes, memberships, assignments, imported tools, and embeddings remain.
    docker compose stop control-worker classifier-worker embedding-worker api >/dev/null 2>&1 || true
    docker compose up -d --wait postgres
    docker compose build api
    docker compose run --rm api \
      taxonomy-platform resume-run --run "$RUN_NAME" --requeue-running
    docker compose up -d --build \
      --scale control-worker=1 \
      --scale classifier-worker="${TEST_CLASSIFIER_WORKERS:-50}" \
      --scale embedding-worker="${TEST_EMBEDDING_WORKERS:-16}" \
      postgres control-worker classifier-worker embedding-worker
    echo "Test run resumed in place: $RUN_NAME"
    echo "Watch it with: ./scripts/test5000.sh status"
    ;;
  status)
    docker compose run --rm --no-deps api \
      taxonomy-platform status --run "$RUN_NAME" --watch
    ;;
  export)
    mkdir -p "$PROJECT_DIR/exports/test5000"
    docker compose build api
    docker compose run --rm api \
      taxonomy-platform export --run "$RUN_NAME" --output "$OUTPUT_DIR"
    echo "Exported to: $PROJECT_DIR/exports/test5000"
    ;;
  stop)
    docker compose stop
    ;;
  *)
    echo "Usage: $0 [run|rerun|resume|status|export|stop]" >&2
    exit 2
    ;;
esac
