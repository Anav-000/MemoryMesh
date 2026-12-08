"""Persistent JSON artifact storage for completed Phase 6 benchmark runs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.core.exceptions import NotFoundError

BENCHMARK_RESULTS_DIR = Path(__file__).resolve().parents[3] / "benchmarks" / "results"
LATEST_RESULT_PATH = BENCHMARK_RESULTS_DIR / "latest.json"


def save_benchmark_artifact(run_payload: dict[str, Any]) -> Path:
    """Persist run JSON artifact atomically and update latest.json."""
    BENCHMARK_RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    run_id = str(run_payload["run_id"])
    run_file = BENCHMARK_RESULTS_DIR / f"{run_id}.json"

    serialized = json.dumps(run_payload, indent=2, ensure_ascii=False) + "\n"
    tmp_run = BENCHMARK_RESULTS_DIR / f".{run_id}.tmp"
    tmp_run.write_text(serialized, encoding="utf-8")
    tmp_run.replace(run_file)

    tmp_latest = BENCHMARK_RESULTS_DIR / ".latest.tmp"
    tmp_latest.write_text(serialized, encoding="utf-8")
    tmp_latest.replace(LATEST_RESULT_PATH)
    return run_file


def _read_json_file(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def list_benchmark_runs(results_dir: Path | None = None) -> list[dict[str, Any]]:
    """List persisted benchmark run summaries sorted newest-first."""
    resolved_dir = results_dir or BENCHMARK_RESULTS_DIR
    if not resolved_dir.exists():
        return []
    summaries: list[dict[str, Any]] = []
    for path in sorted(resolved_dir.glob("*.json"), reverse=True):
        if path.name == "latest.json":
            continue
        try:
            data = _read_json_file(path)
        except Exception:
            continue
        summaries.append(
            {
                "run_id": data["run_id"],
                "status": data["status"],
                "evaluation_split": data["evaluation_split"],
                "dataset_version": data["dataset_version"],
                "dataset_hash": data["dataset_hash"],
                "total_cases": data["total_cases"],
                "started_at": data["started_at"],
                "completed_at": data.get("completed_at"),
                "total_execution_ms": data.get("total_execution_ms"),
                "methods": list(data.get("methods", {}).keys()),
                "has_ablations": bool(data.get("ablations")),
            }
        )
    summaries.sort(key=lambda s: str(s.get("started_at", "")), reverse=True)
    return summaries


def get_latest_benchmark_run(results_dir: Path | None = None) -> dict[str, Any]:
    """Load the latest persisted benchmark artifact or raise 404."""
    resolved_dir = results_dir or BENCHMARK_RESULTS_DIR
    latest_path = resolved_dir / "latest.json"
    if not latest_path.exists():
        raise NotFoundError(
            "No completed benchmark run has been persisted yet. Execute 'python -m scripts.run_benchmarks' first.",
            code="benchmark_not_found",
        )
    return _read_json_file(latest_path)


def get_benchmark_run(
    run_id: str, results_dir: Path | None = None
) -> dict[str, Any]:
    """Load a specific benchmark run artifact by run_id or raise 404."""
    resolved_dir = results_dir or BENCHMARK_RESULTS_DIR
    # Prevent path traversal by rejecting non-safe filenames
    safe_id = Path(run_id).name
    if safe_id != run_id or ".." in run_id or "/" in run_id or "\\" in run_id:
        raise NotFoundError(
            f"Invalid benchmark run identifier '{run_id}'.",
            code="benchmark_not_found",
        )
    target = resolved_dir / f"{safe_id}.json"
    if not target.exists():
        raise NotFoundError(
            f"Benchmark run '{run_id}' was not found.",
            code="benchmark_not_found",
        )
    return _read_json_file(target)


def filter_benchmark_run_cases(
    run_payload: dict[str, Any],
    *,
    method: str | None = None,
    category: str | None = None,
    passed: bool | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[dict[str, Any]], int]:
    """Filter per-case results across persisted method evaluations."""
    methods_dict: dict[str, Any] = run_payload.get("methods", {})
    collected: list[dict[str, Any]] = []
    for m_name, m_data in methods_dict.items():
        if method and m_name != method:
            continue
        for c in m_data.get("case_outcomes", []):
            if category and c.get("category") != category:
                continue
            if passed is not None and c.get("passed") is not passed:
                continue
            collected.append(c)

    total = len(collected)
    return collected[offset : offset + limit], total
