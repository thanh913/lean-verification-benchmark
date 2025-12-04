# Kimina Server Benchmark

Benchmark tool for testing Kimina Lean Server performance using HuggingFace datasets.

## Installation

```bash
cd benchmark-kimina-server
uv sync
```

## Usage

```bash
# Basic usage (100 samples, 10 concurrent requests)
uv run benchmark.py --api-url https://your-server/verification

# With API key
uv run benchmark.py --api-url https://your-server/verification --api-key YOUR_KEY

# High concurrency benchmark
uv run benchmark.py \
  --api-url https://your-server/verification \
  --api-key YOUR_KEY \
  -n 1000 \
  -c 20 \
  -b 8

# Save results
uv run benchmark.py \
  --api-url https://your-server/verification \
  -n 500 \
  -o ./results/run1
```

## Options

| Flag | Description | Default |
|------|-------------|---------|
| `--api-url` | Server URL | `$KIMINA_API_URL` or `http://localhost:8000` |
| `--api-key` | Authentication token | `$KIMINA_API_KEY` |
| `--dataset` | HuggingFace dataset | `Goedel-LM/Lean-workbook-proofs` |
| `--split` | Dataset split | `train` |
| `-n, --num-samples` | Number of samples | `100` |
| `-b, --batch-size` | Batch size per request | `8` |
| `-c, --concurrency` | Concurrent requests | `10` |
| `-t, --timeout` | Timeout per snippet (seconds) | `60` |
| `-o, --output-dir` | Save results to directory | None |

## Environment Variables

```bash
export KIMINA_API_URL=https://your-server/verification
export KIMINA_API_KEY=your_api_key
```

## Example Output

```
2024-01-01 12:00:00 - INFO - Benchmarking https://your-server/verification
2024-01-01 12:00:00 - INFO - Loading dataset: Goedel-LM/Lean-workbook-proofs
2024-01-01 12:00:01 - INFO - Loaded 100 samples
2024-01-01 12:00:01 - INFO - Concurrency: 10, Batch size: 8
Processing batches: 100%|████████████| 13/13 [00:15<00:00]
============================================================
BENCHMARK RESULTS
============================================================
Total samples:    100
Valid:            85 (85.0%)
Sorry:            5 (5.0%)
Lean Error:       10 (10.0%)
Timeout Error:    0
REPL Error:       0
Server Error:     0
------------------------------------------------------------
Total CPU Time:   45.23s
Avg CPU Time:     0.45s/snippet
Wall Time:        15.32s
Throughput:       6.53 snippets/s
============================================================
```
