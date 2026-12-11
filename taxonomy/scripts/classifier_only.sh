#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$PROJECT_DIR"

start_workers() {
  docker compose up -d --build \
    --scale control-worker=1 \
    --scale classifier-worker="${CLASSIFIER_WORKERS:-70}" \
    --scale embedding-worker="${EMBEDDING_WORKERS:-16}" \
    postgres control-worker classifier-worker embedding-worker
}

mount_inputs() {
  INPUT_MOUNTS=()
  CONTAINER_INPUTS=()
  local index=0
  local input absolute target
  for input in "$@"; do
    absolute="$(cd "$(dirname "$input")" && pwd)/$(basename "$input")"
    if [[ -d "$absolute" ]]; then
      target="/imports/input-${index}"
    elif [[ -f "$absolute" && "${absolute##*.}" == "jsonl" ]]; then
      target="/imports/input-${index}.jsonl"
    else
      echo "Expected an existing JSONL file or directory: $input" >&2
      exit 2
    fi
    INPUT_MOUNTS+=(--volume "${absolute}:${target}:ro")
    CONTAINER_INPUTS+=("${target}")
    index=$((index + 1))
  done
}

mode="${1:-}"
case "$mode" in
  run)
    if [[ $# -lt 4 ]]; then
      echo "Usage: $0 run RUN_NAME TAXONOMY_JSON [--replace] [--reuse-assignments FILE] JSONL_OR_DIRECTORY..." >&2
      exit 2
    fi
    run_name="$2"
    taxonomy_file="$(cd "$(dirname "$3")" && pwd)/$(basename "$3")"
    shift 3
    replace_flag=()
    reuse_file=""
    while [[ "${1:-}" == --* ]]; do
      case "$1" in
        --replace)
          replace_flag=(--replace)
          shift
          ;;
        --reuse-assignments)
          if [[ $# -lt 2 ]]; then
            echo "--reuse-assignments requires a JSONL file." >&2
            exit 2
          fi
          reuse_file="$(cd "$(dirname "$2")" && pwd)/$(basename "$2")"
          shift 2
          ;;
        *)
          echo "Unknown option: $1" >&2
          exit 2
          ;;
      esac
    done
    if [[ $# -lt 1 ]]; then
      echo "At least one JSONL file or directory is required." >&2
      exit 2
    fi
    if [[ ! -f "$taxonomy_file" || "${taxonomy_file##*.}" != "json" ]]; then
      echo "Expected a supplied taxonomy JSON file: $taxonomy_file" >&2
      exit 2
    fi
    if [[ -z "$reuse_file" && -f "$(dirname "$taxonomy_file")/reusable_assignments.jsonl" ]]; then
      reuse_file="$(dirname "$taxonomy_file")/reusable_assignments.jsonl"
    fi
    reuse_mount=()
    reuse_args=()
    if [[ -n "$reuse_file" ]]; then
      if [[ ! -f "$reuse_file" ]]; then
        echo "Expected a reusable-assignment JSONL file: $reuse_file" >&2
        exit 2
      fi
      reuse_mount=(--volume "$reuse_file:/imports/reusable-assignments.jsonl:ro")
      reuse_args=(--reuse-assignments /imports/reusable-assignments.jsonl)
      echo "Verified assignment reuse enabled: $reuse_file"
    fi
    mount_inputs "$@"
    docker compose stop control-worker classifier-worker embedding-worker api >/dev/null 2>&1 || true
    docker compose up -d --wait postgres
    docker compose build api
    docker compose run --rm "${INPUT_MOUNTS[@]}" api \
      taxonomy-platform validate-inputs "${CONTAINER_INPUTS[@]}" \
      --stable-seconds "${INPUT_STABLE_SECONDS:-5}"
    docker compose run --rm "${INPUT_MOUNTS[@]}" api \
      taxonomy-platform ingest "${replace_flag[@]}" \
      --skip-embeddings \
      --chunk-size "${INGEST_CHUNK_SIZE:-500}" "${CONTAINER_INPUTS[@]}"
    docker compose run --rm "${reuse_mount[@]}" \
      --volume "$taxonomy_file:/imports/supplied-taxonomy.json:ro" \
      api taxonomy-platform create-classifier-only-run \
      --name "$run_name" --taxonomy /imports/supplied-taxonomy.json \
      "${reuse_args[@]}"
    start_workers
    echo "Classifier-only run created: $run_name"
    echo "Watch it with: $0 status $run_name"
    ;;
  map-existing)
    if [[ $# -lt 3 || $# -gt 5 ]]; then
      echo "Usage: $0 map-existing RUN_NAME TAXONOMY_JSON [--reuse-assignments FILE]" >&2
      exit 2
    fi
    run_name="$2"
    taxonomy_file="$(cd "$(dirname "$3")" && pwd)/$(basename "$3")"
    shift 3
    reuse_file=""
    if [[ $# -gt 0 ]]; then
      if [[ "$1" != "--reuse-assignments" || $# -ne 2 ]]; then
        echo "Usage: $0 map-existing RUN_NAME TAXONOMY_JSON [--reuse-assignments FILE]" >&2
        exit 2
      fi
      reuse_file="$(cd "$(dirname "$2")" && pwd)/$(basename "$2")"
    fi
    if [[ ! -f "$taxonomy_file" || "${taxonomy_file##*.}" != "json" ]]; then
      echo "Expected a supplied taxonomy JSON file: $taxonomy_file" >&2
      exit 2
    fi
    if [[ -z "$reuse_file" && -f "$(dirname "$taxonomy_file")/reusable_assignments.jsonl" ]]; then
      reuse_file="$(dirname "$taxonomy_file")/reusable_assignments.jsonl"
    fi
    reuse_mount=()
    reuse_args=()
    if [[ -n "$reuse_file" ]]; then
      if [[ ! -f "$reuse_file" ]]; then
        echo "Expected a reusable-assignment JSONL file: $reuse_file" >&2
        exit 2
      fi
      reuse_mount=(--volume "$reuse_file:/imports/reusable-assignments.jsonl:ro")
      reuse_args=(--reuse-assignments /imports/reusable-assignments.jsonl)
      echo "Verified assignment reuse enabled: $reuse_file"
    fi
    docker compose up -d --wait postgres
    docker compose build api
    docker compose run --rm "${reuse_mount[@]}" \
      --volume "$taxonomy_file:/imports/supplied-taxonomy.json:ro" \
      api taxonomy-platform create-classifier-only-run \
      --name "$run_name" --taxonomy /imports/supplied-taxonomy.json \
      "${reuse_args[@]}"
    start_workers
    echo "Existing database tools are being mapped in run: $run_name"
    ;;
  status)
    run_name="${2:-latest}"
    docker compose run --rm api taxonomy-platform status --run "$run_name" --watch
    ;;
  reviews)
    run_name="${2:-latest}"
    output_dir="/exports/classifier-only-${run_name}"
    mkdir -p "$PROJECT_DIR/exports/classifier-only-${run_name}"
    docker compose run --rm api taxonomy-platform export \
      --run "$run_name" --output "$output_dir" --no-full-assignments
    echo "Human review: $PROJECT_DIR/exports/classifier-only-${run_name}/human_review.jsonl"
    ;;
  reconcile-reviews)
    run_name="${2:-latest}"
    docker compose run --rm api taxonomy-platform reconcile-reviews --run "$run_name"
    ;;
  cluster-repair)
    run_name="${2:-latest}"
    target_tools="${3:-}"
    if [[ -z "$target_tools" || $# -ne 3 ]]; then
      echo "Usage: $0 cluster-repair RUN_NAME TARGET_TOOLS" >&2
      exit 2
    fi
    docker compose run --rm api taxonomy-platform cluster-repair-reviews \
      --run "$run_name" --target-tools "$target_tools"
    start_workers
    echo "Cluster coverage repair started. Watch it with: $0 status $run_name"
    ;;
  repair)
    run_name="${2:-latest}"
    shift 2 || true
    repair_args=()
    while [[ $# -gt 0 ]]; do
      case "$1" in
        --top-n|--sample-size)
          if [[ $# -lt 2 ]]; then
            echo "Usage: $0 repair RUN_NAME [--top-n N] [--sample-size N]" >&2
            exit 2
          fi
          repair_args+=("$1" "$2")
          shift 2
          ;;
        *)
          echo "Usage: $0 repair RUN_NAME [--top-n N] [--sample-size N]" >&2
          exit 2
          ;;
      esac
    done
    docker compose run --rm api taxonomy-platform repair-reviews --run "$run_name" "${repair_args[@]}"
    start_workers
    echo "Review repair started. Watch it with: $0 status $run_name"
    ;;
  export)
    run_name="${2:-latest}"
    output_dir="/exports/classifier-only-${run_name}"
    mkdir -p "$PROJECT_DIR/exports/classifier-only-${run_name}"
    docker compose run --rm api taxonomy-platform export \
      --run "$run_name" --output "$output_dir"
    echo "Exported to: $PROJECT_DIR/exports/classifier-only-${run_name}"
    ;;
  stop)
    docker compose stop control-worker classifier-worker embedding-worker
    ;;
  *)
    echo "Usage: $0 [run|map-existing|status|reviews|reconcile-reviews|cluster-repair|repair|export|stop] ..." >&2
    exit 2
    ;;
esac
