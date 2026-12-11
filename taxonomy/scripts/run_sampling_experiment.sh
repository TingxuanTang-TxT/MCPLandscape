#!/bin/sh
set -eu

PROJECT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
OUTPUT_DIR=${1:-/exports/pilot-experiment/router-parity}
MODE=${2:-prepare}
CONTROL_WORKERS=${SAMPLING_CONTROL_WORKERS:-0}
CLASSIFIER_WORKERS=${SAMPLING_CLASSIFIER_WORKERS:-${CLASSIFIER_WORKERS:-50}}
EMBEDDING_WORKERS=${SAMPLING_EMBEDDING_WORKERS:-${EMBEDDING_WORKERS:-16}}

cd "$PROJECT_DIR"

if [ "$MODE" = "execute" ]; then
  docker compose run --rm api taxonomy-sampling-experiment \
    --config /app/experiments/sampling/runtime.example.json \
    --experiment-config /app/experiments/sampling/experiment.example.json \
    --output "$OUTPUT_DIR" \
    --control-workers "$CONTROL_WORKERS" \
    --classifier-workers "$CLASSIFIER_WORKERS" \
    --embedding-workers "$EMBEDDING_WORKERS" \
    --execute --resume
else
  docker compose run --rm api taxonomy-sampling-experiment \
    --config /app/experiments/sampling/runtime.example.json \
    --experiment-config /app/experiments/sampling/experiment.example.json \
    --output "$OUTPUT_DIR" \
    --control-workers "$CONTROL_WORKERS" \
    --classifier-workers "$CLASSIFIER_WORKERS" \
    --embedding-workers "$EMBEDDING_WORKERS" \
    --resume
fi
