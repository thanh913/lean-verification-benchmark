#!/usr/bin/env bash
# Benchmark Kimina Lean Server.
# Edit the variables below instead of passing CLI args.
set -euo pipefail

# --- Server ---
API_URL="https://containers.datacrunch.io/verification"

# --- Benchmark ---
NUM=1000                          # number of samples
BATCH_SIZE=1                     # batch size per request
CONCURRENCY=200                   # concurrent requests
TIMEOUT=60                       # timeout per snippet (seconds)

# --- Dataset ---
DATASET="Goedel-LM/Lean-workbook-proofs"
SPLIT="train"

# --- Output (optional, leave empty to skip saving) ---
OUTPUT_DIR=""

# Move to script directory
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Build command
CMD=(
  uv run benchmark.py
  --api-url "$API_URL"
  --api-key "$KIMINA_API_KEY"
  --dataset "$DATASET"
  --split "$SPLIT"
  -n "$NUM"
  -b "$BATCH_SIZE"
  -c "$CONCURRENCY"
  -t "$TIMEOUT"
)

# Add output dir if specified
if [[ -n "$OUTPUT_DIR" ]]; then
  CMD+=(-o "$OUTPUT_DIR")
fi

# Run (KIMINA_API_KEY must be set)
"${CMD[@]}"
