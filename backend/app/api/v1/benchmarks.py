"""Read-only REST endpoints for persisted Phase 6 empirical benchmark artifacts."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, status

from app.schemas.health import ErrorResponse
from app.services.benchmark.dataset import load_dataset
from app.services.benchmark.store import (
    filter_benchmark_run_cases,
    get_benchmark_run,
    get_latest_benchmark_run,
    list_benchmark_runs,
)

router = APIRouter(prefix="/benchmarks", tags=["Benchmarks"])


@router.get(
    "",
    status_code=status.HTTP_200_OK,
    summary="List persisted benchmark runs and frozen dataset metadata",
)
def list_benchmarks() -> dict[str, Any]:
    bundle = load_dataset(split="all")
    runs = list_benchmark_runs()
    return {
        "dataset": {
            "dataset_version": bundle.dataset_version,
            "dataset_hash": bundle.content_hash,
            "total_cases": len(bundle.cases),
            "dev_cases": bundle.dev_count,
            "held_out_cases": bundle.held_out_count,
            "category_counts": bundle.category_counts,
            "domain_counts": bundle.domain_counts,
        },
        "cli_command": "python -m scripts.run_benchmarks --split held_out",
        "runs": runs,
        "total_runs": len(runs),
    }


@router.get(
    "/latest",
    status_code=status.HTTP_200_OK,
    responses={404: {"model": ErrorResponse, "description": "No benchmark artifact found"}},
    summary="Fetch full artifact for the latest completed benchmark run",
)
def get_latest_benchmark() -> dict[str, Any]:
    return get_latest_benchmark_run()


@router.get(
    "/{run_id}",
    status_code=status.HTTP_200_OK,
    responses={404: {"model": ErrorResponse, "description": "Benchmark run not found"}},
    summary="Fetch full persisted benchmark artifact by run_id",
)
def get_benchmark_by_id(run_id: str) -> dict[str, Any]:
    return get_benchmark_run(run_id)


@router.get(
    "/{run_id}/cases",
    status_code=status.HTTP_200_OK,
    responses={404: {"model": ErrorResponse, "description": "Benchmark run not found"}},
    summary="Filter paginated per-case results for a persisted benchmark run",
)
def get_benchmark_cases(
    run_id: str,
    method: str | None = Query(default=None, max_length=64),
    category: str | None = Query(default=None, max_length=64),
    passed: bool | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    run_data = get_benchmark_run(run_id)
    items, total = filter_benchmark_run_cases(
        run_data,
        method=method,
        category=category,
        passed=passed,
        limit=limit,
        offset=offset,
    )
    return {
        "run_id": run_data["run_id"],
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
    }
