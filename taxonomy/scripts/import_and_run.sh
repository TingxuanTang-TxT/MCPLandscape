#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ $# -lt 2 ]]; then
  echo "Usage: $0 RUN_NAME [--replace] JSONL_OR_DIRECTORY..." >&2
  exit 2
fi
run_name="$1"
shift
replace_flag=()
if [[ "${1:-}" == "--replace" ]]; then
  replace_flag=(--replace)
  shift
fi
if [[ $# -lt 1 ]]; then
  echo "At least one JSONL file or directory is required." >&2
  exit 2
fi
mounts=()
container_inputs=()
index=0
for input in "$@"; do
  absolute="$(cd "$(dirname "$input")" && pwd)/$(basename "$input")"
  if [[ -d "$absolute" ]]; then
    target="/imports/input-${index}"
  elif [[ -f "$absolute" && "${absolute##*.}" == "jsonl" ]]; then
    # Keep the JSONL suffix because the ingestion layer validates file types by
    # extension inside the container.
    target="/imports/input-${index}.jsonl"
  else
    echo "Expected an existing JSONL file or directory: $input" >&2
    exit 2
  fi
  mounts+=(--volume "${absolute}:${target}:ro")
  container_inputs+=("${target}")
  index=$((index + 1))
done
# Avoid reading a JSONL while it is still being copied or generated. Only
# PostgreSQL is needed during ingestion; starting dozens of workers first would
# waste memory and increase WAL/checkpoint pressure.
docker compose up -d --wait postgres
docker compose run --rm "${mounts[@]}" api \
  taxonomy-platform validate-inputs "${container_inputs[@]}" --stable-seconds "${INPUT_STABLE_SECONDS:-5}"
# Release memory and database connections during a large import. Existing jobs
# remain resumable and the same services are restarted after bootstrap.
docker compose stop control-worker classifier-worker embedding-worker api
docker compose run --rm "${mounts[@]}" api \
  taxonomy-platform bootstrap --name "$run_name" "${replace_flag[@]}" \
  --chunk-size "${INGEST_CHUNK_SIZE:-500}" "${container_inputs[@]}"
./scripts/start.sh
echo "Run created. Use ./scripts/status.sh to watch it."
