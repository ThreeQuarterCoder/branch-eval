#!/usr/bin/env bash
# Assumption: the Hugging Face dataset repo id is exactly birdsql/livesqlbench-base-lite-sqlite.
set -euo pipefail
OUT_DIR="${SWARM_DATASET_PATH:-data/livesqlbench}"
mkdir -p "$OUT_DIR"
echo "Fetching LiveSQLBench Base-Lite SQLite from Hugging Face..."
pip install --quiet hf hf-cli
hf download birdsql/livesqlbench-base-lite-sqlite --repo-type dataset --local-dir "$OUT_DIR"
echo "Done. Dataset downloaded to $OUT_DIR."
echo "You may want to pip uninstall huggingface_hub afterwards."
