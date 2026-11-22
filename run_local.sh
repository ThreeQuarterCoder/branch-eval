#!/usr/bin/env bash
# Assumption: SWARM_LICENSE_KEY is optional — without it the swarm reports
# "unavailable" and the baseline-only results are still written (exit 1).
set -euo pipefail

if [ ! -f .env ]; then
    echo "ERROR: .env not found." >&2
    echo "Copy .env.example to .env (or .env.local.example for baseline-only local dev)." >&2
    exit 2
fi
set -a; source .env; set +a

: "${OPENROUTER_API_KEY:?OPENROUTER_API_KEY not set in .env}"

# SWARM_LICENSE_KEY is optional. If unset or rejected, the gate fails
# gracefully and the harness reports the swarm as "unavailable".

if ! ls vendor/*.whl >/dev/null 2>&1; then
    echo "ERROR: no wheels found in vendor/." >&2
    echo "Place swarm-comms, swarm-forge, swarm-sentinel, swarm-atlas wheels in vendor/." >&2
    echo "See README.md section 'Setup'." >&2
    exit 2
fi

if [ ! -d "${SWARM_DATASET_PATH:-data/livesqlbench}" ]; then
    echo "ERROR: dataset not found at ${SWARM_DATASET_PATH:-data/livesqlbench}." >&2
    echo "Run: bash scripts/fetch_data.sh" >&2
    exit 2
fi

echo "Installing wheels from vendor/..."
pip install --quiet --no-index --find-links=vendor \
    swarm-comms swarm-forge swarm-sentinel swarm-atlas

python -m harness.evaluate --output "${SWARM_RESULTS_DIR:-results}" "$@"
