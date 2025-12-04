#!/usr/bin/env python3
"""
Benchmark script for Kimina Lean Server.

Uses the Goedel-LM/Lean-workbook-proofs dataset by default.
"""

import argparse
import asyncio
import json
import logging
import os
import time
from dataclasses import dataclass
from pathlib import Path

import httpx
from datasets import load_dataset, load_dataset_builder
from tqdm.asyncio import tqdm_asyncio

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


@dataclass
class BenchmarkConfig:
    api_url: str
    api_key: str | None
    dataset_name: str
    split: str
    n: int
    batch_size: int
    concurrency: int
    timeout: int
    output_dir: Path | None


@dataclass
class SnippetResult:
    id: str
    status: str  # valid, sorry, lean_error, repl_error, timeout_error, server_error
    time: float | None
    response: dict | None
    error: str | None


def classify_result(result: dict) -> tuple[str, float | None]:
    """Classify a single result from the server response."""
    custom_id = result.get("custom_id", "unknown")
    response = result.get("response")

    if response is None:
        return "server_error", None

    # Check for error field (server/repl level error)
    if "message" in response and isinstance(response.get("message"), str):
        error_msg = response["message"]
        if "timed out" in error_msg.lower():
            return "timeout_error", response.get("time")
        return "repl_error", response.get("time")

    time_taken = response.get("time")
    messages = response.get("messages", [])
    sorries = response.get("sorries", [])

    # Check for errors in messages
    has_error = any(m.get("severity") == "error" for m in messages)
    has_sorry = len(sorries) > 0 if sorries else False

    if has_error:
        return "lean_error", time_taken
    elif has_sorry:
        return "sorry", time_taken
    else:
        return "valid", time_taken


async def verify_batch(
    client: httpx.AsyncClient,
    url: str,
    headers: dict,
    codes: list[dict],
    timeout: int,
) -> list[dict]:
    """Send a batch of codes to the server for verification."""
    payload = {
        "codes": codes,
        "timeout": timeout,
        "infotree_type": "original",
    }

    try:
        response = await client.post(url, json=payload, headers=headers)
        response.raise_for_status()
        return response.json().get("results", [])
    except httpx.TimeoutException:
        return [{"custom_id": c["custom_id"], "response": {"message": "HTTP request timed out"}} for c in codes]
    except Exception as e:
        logger.error(f"Batch request failed: {e}")
        return [{"custom_id": c["custom_id"], "response": None} for c in codes]


async def run_benchmark(config: BenchmarkConfig) -> list[SnippetResult]:
    """Run the benchmark against the Kimina server."""

    # Load dataset
    logger.info(f"Loading dataset: {config.dataset_name}")
    builder = load_dataset_builder(config.dataset_name)
    columns = list(builder.info.features) if builder.info.features else []

    # Determine column names based on dataset
    if config.dataset_name == "Goedel-LM/Lean-workbook-proofs":
        id_col = "problem_id"
        code_col = "full_proof"
    else:
        # Try to auto-detect
        id_col = next((c for c in columns if "id" in c.lower()), columns[0])
        code_col = next((c for c in columns if c in ["code", "proof", "full_proof"]), columns[1])

    dataset = load_dataset(config.dataset_name, split=f"{config.split}[:{config.n}]")

    # Prepare codes
    codes = [
        {"custom_id": str(sample[id_col]), "proof": sample[code_col]}
        for sample in dataset
    ]

    logger.info(f"Loaded {len(codes)} samples")
    logger.info(f"Concurrency: {config.concurrency}, Batch size: {config.batch_size}")

    # Create batches
    batches = [codes[i:i + config.batch_size] for i in range(0, len(codes), config.batch_size)]

    # Setup HTTP client
    headers = {"Content-Type": "application/json"}
    if config.api_key:
        headers["Authorization"] = f"Bearer {config.api_key}"

    url = config.api_url.rstrip("/") + "/verify"

    # Run with concurrency control
    semaphore = asyncio.Semaphore(config.concurrency)
    all_results: list[dict] = []

    async with httpx.AsyncClient(timeout=httpx.Timeout(config.timeout + 60)) as client:

        async def process_batch(batch: list[dict]) -> list[dict]:
            async with semaphore:
                return await verify_batch(client, url, headers, batch, config.timeout)

        tasks = [process_batch(batch) for batch in batches]

        start_time = time.time()
        batch_results = await tqdm_asyncio.gather(*tasks, desc="Processing batches")
        elapsed = time.time() - start_time

    # Flatten results
    for batch_result in batch_results:
        all_results.extend(batch_result)

    # Classify results
    snippet_results = []
    for result in all_results:
        status, time_taken = classify_result(result)
        snippet_results.append(SnippetResult(
            id=result.get("custom_id", "unknown"),
            status=status,
            time=time_taken,
            response=result.get("response"),
            error=result.get("error"),
        ))

    # Print summary
    print_summary(snippet_results, elapsed)

    # Save results if output dir specified
    if config.output_dir:
        save_results(config, snippet_results, elapsed)

    return snippet_results


def print_summary(results: list[SnippetResult], elapsed: float) -> None:
    """Print a summary table of the benchmark results."""
    n = len(results)

    counts = {
        "valid": 0,
        "sorry": 0,
        "lean_error": 0,
        "timeout_error": 0,
        "repl_error": 0,
        "server_error": 0,
    }

    cpu_times = []
    for r in results:
        counts[r.status] = counts.get(r.status, 0) + 1
        if r.time is not None:
            cpu_times.append(r.time)

    total_cpu = sum(cpu_times)
    avg_cpu = total_cpu / len(cpu_times) if cpu_times else 0

    def pct(count: int) -> str:
        if count == 0:
            return "0"
        p = 100 * count / n
        return f"{count} ({p:.1f}%)"

    logger.info("=" * 60)
    logger.info("BENCHMARK RESULTS")
    logger.info("=" * 60)
    logger.info(f"Total samples:    {n}")
    logger.info(f"Valid:            {pct(counts['valid'])}")
    logger.info(f"Sorry:            {pct(counts['sorry'])}")
    logger.info(f"Lean Error:       {pct(counts['lean_error'])}")
    logger.info(f"Timeout Error:    {pct(counts['timeout_error'])}")
    logger.info(f"REPL Error:       {pct(counts['repl_error'])}")
    logger.info(f"Server Error:     {pct(counts['server_error'])}")
    logger.info("-" * 60)
    logger.info(f"Total CPU Time:   {total_cpu:.2f}s")
    logger.info(f"Avg CPU Time:     {avg_cpu:.2f}s/snippet")
    logger.info(f"Wall Time:        {elapsed:.2f}s")
    logger.info(f"Throughput:       {n / elapsed:.2f} snippets/s")
    logger.info("=" * 60)


def save_results(config: BenchmarkConfig, results: list[SnippetResult], elapsed: float) -> None:
    """Save benchmark results to JSON files."""
    config.output_dir.mkdir(parents=True, exist_ok=True)

    # Save metadata
    metadata = {
        "api_url": config.api_url,
        "dataset_name": config.dataset_name,
        "split": config.split,
        "n": config.n,
        "batch_size": config.batch_size,
        "concurrency": config.concurrency,
        "timeout": config.timeout,
        "elapsed_seconds": elapsed,
        "throughput": len(results) / elapsed,
    }

    with open(config.output_dir / "metadata.json", "w") as f:
        json.dump(metadata, f, indent=2)

    # Save detailed results
    results_data = [
        {
            "id": r.id,
            "status": r.status,
            "time": r.time,
            "error": r.error,
        }
        for r in results
    ]

    with open(config.output_dir / "results.json", "w") as f:
        json.dump(results_data, f, indent=2)

    logger.info(f"Results saved to {config.output_dir}")


def main():
    parser = argparse.ArgumentParser(description="Benchmark Kimina Lean Server")

    parser.add_argument(
        "--api-url",
        default=os.environ.get("KIMINA_API_URL", "http://localhost:8000"),
        help="Kimina server URL (default: $KIMINA_API_URL or http://localhost:8000)",
    )
    parser.add_argument(
        "--api-key",
        default=os.environ.get("KIMINA_API_KEY"),
        help="API key for authentication (default: $KIMINA_API_KEY)",
    )
    parser.add_argument(
        "--dataset",
        default="Goedel-LM/Lean-workbook-proofs",
        help="HuggingFace dataset name (default: Goedel-LM/Lean-workbook-proofs)",
    )
    parser.add_argument(
        "--split",
        default="train",
        help="Dataset split (default: train)",
    )
    parser.add_argument(
        "-n", "--num-samples",
        type=int,
        default=100,
        help="Number of samples to benchmark (default: 100)",
    )
    parser.add_argument(
        "-b", "--batch-size",
        type=int,
        default=8,
        help="Batch size per request (default: 8)",
    )
    parser.add_argument(
        "-c", "--concurrency",
        type=int,
        default=10,
        help="Number of concurrent requests (default: 10)",
    )
    parser.add_argument(
        "-t", "--timeout",
        type=int,
        default=60,
        help="Timeout per snippet in seconds (default: 60)",
    )
    parser.add_argument(
        "-o", "--output-dir",
        type=Path,
        default=None,
        help="Directory to save results (optional)",
    )

    args = parser.parse_args()

    config = BenchmarkConfig(
        api_url=args.api_url,
        api_key=args.api_key,
        dataset_name=args.dataset,
        split=args.split,
        n=args.num_samples,
        batch_size=args.batch_size,
        concurrency=args.concurrency,
        timeout=args.timeout,
        output_dir=args.output_dir,
    )

    logger.info(f"Benchmarking {config.api_url}")
    asyncio.run(run_benchmark(config))


if __name__ == "__main__":
    main()
