"""CLI entrypoint for reproducible Phase 6 comparative MemoryMesh evaluation.

Usage:
    cd d:\\MemoryMesh\\backend
    .\\.venv\\Scripts\\python.exe -m scripts.run_benchmarks --split held_out
"""

from __future__ import annotations

import argparse
import sys
from typing import Literal

from app.services.benchmark.runner import execute_full_benchmark


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Execute reproducible MemoryMesh empirical benchmark suite."
    )
    parser.add_argument(
        "--split",
        choices=("held_out", "dev", "all"),
        default="held_out",
        help="Dataset split to evaluate (default: held_out).",
    )
    parser.add_argument(
        "--skip-ablations",
        action="store_true",
        help="Skip 4-way component ablation study.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=20261206,
        help="Deterministic random seed.",
    )
    args = parser.parse_args()

    split_val: Literal["all", "dev", "held_out"] = args.split
    print(f"[MemoryMesh Benchmark] Running split={split_val}, ablations={not args.skip_ablations}...")
    try:
        artifact = execute_full_benchmark(
            split=split_val,
            include_ablations=not args.skip_ablations,
            seed=args.seed,
            persist=True,
        )
    except Exception as exc:
        print(f"[MemoryMesh Benchmark] FAILED: {exc}", file=sys.stderr)
        return 1

    print(
        f"[MemoryMesh Benchmark] Completed run_id={artifact['run_id']} "
        f"({artifact['total_cases']} cases, cold_start={artifact['cold_start_init_ms']} ms, "
        f"total={artifact['total_execution_ms']} ms)"
    )
    for m_name, m_data in artifact["methods"].items():
        auth = m_data["authoritative_retrieval_accuracy"]
        stale = m_data["stale_memory_retrieval_rate"]
        dec = m_data["reconciliation_decision_accuracy"]
        far = m_data["false_acceptance_rate"]
        lat = m_data["latency_ms"]["warm_mean_ms"]
        print(
            f"  - {m_name:16s} | auth={auth['value']} ({auth['numerator']}/{auth['denominator']}) "
            f"| stale={stale['value']} | dec={dec['value']} | far={far['value']} | warm_mean={lat} ms"
        )
    if artifact.get("ablations"):
        print("[Ablation Summary]")
        for a_name, a_data in artifact["ablations"].items():
            auth = a_data["authoritative_retrieval_accuracy"]
            dec = a_data["reconciliation_decision_accuracy"]
            print(f"  - {a_name:18s} | auth={auth['value']} | dec={dec['value']}")
    print(
        f"[Failure Analysis] memorymesh_failed={artifact['failure_analysis']['memorymesh_failed_count']} "
        f"| taxonomy={artifact['failure_analysis']['taxonomy_counts']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
