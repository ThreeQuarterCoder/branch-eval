#!/usr/bin/env bash
# Single-task smoke test for local debugging.
set -euo pipefail
set -a; source .env; set +a
LIMIT="${1:-2}"
OUT="${SWARM_DEBUG_OUT:-results/debug}"
python -m harness.evaluate --limit "$LIMIT" --output "$OUT"
