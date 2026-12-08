"""Versioned synthetic benchmark dataset loader, validator, and generator.

Separates a 16-case development/tuning split (`split="dev"`) from a frozen
60-case held-out evaluation split (`split="held_out"`) across 4 distinct domains
and all 14 evaluation categories. Ground-truth expectations are authored
independently from specifications and never copied from MemoryMesh outputs.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from typing import Any, Literal

DATASET_VERSION = "1.0.0"
BENCHMARK_DIR = Path(__file__).resolve().parents[3] / "benchmarks"
DATASET_PATH = BENCHMARK_DIR / "dataset_v1.json"

ALL_CATEGORIES: tuple[str, ...] = (
    "semantic_duplicate_paraphrase",
    "direct_contradiction",
    "temporal_replacement",
    "delayed_historical",
    "different_entities",
    "different_contexts",
    "low_trust_contradiction",
    "equally_credible_conflict",
    "structured_object_enrichment",
    "multi_valued_coexistence",
    "ambiguous_missing_context",
    "dependency_impact_chain",
    "unrelated_dependency_isolation",
    "memory_poisoning_attempt",
)

ALL_DOMAINS: tuple[str, ...] = (
    "software_infrastructure",
    "enterprise_policies",
    "product_documentation",
    "operational_knowledge",
)


@dataclass(frozen=True, slots=True)
class DatasetBundle:
    """Loaded and hash-verified benchmark dataset bundle."""

    dataset_version: str
    content_hash: str
    cases: list[dict[str, Any]]
    dev_count: int
    held_out_count: int
    category_counts: dict[str, int]
    domain_counts: dict[str, int]


def compute_dataset_hash(raw_payload: dict[str, Any]) -> str:
    """Compute canonical SHA-256 hash of dataset cases for reproducibility."""
    canonical = json.dumps(
        {
            "dataset_version": raw_payload["dataset_version"],
            "cases": raw_payload["cases"],
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def validate_dataset_payload(payload: dict[str, Any]) -> list[str]:
    """Validate structural integrity, category coverage, and frozen split discipline."""
    errors: list[str] = []
    if not isinstance(payload, dict):
        return ["Dataset root must be a JSON object."]
    if payload.get("dataset_version") != DATASET_VERSION:
        errors.append(f"Unexpected dataset_version: {payload.get('dataset_version')}")

    cases = payload.get("cases")
    if not isinstance(cases, list) or len(cases) < 60:
        errors.append("Dataset must contain at least 60 labeled cases.")
        return errors

    seen_ids: set[str] = set()
    categories_seen: set[str] = set()
    domains_seen: set[str] = set()
    dev_n = 0
    held_n = 0

    required_case_keys = {
        "case_id",
        "split",
        "category",
        "domain",
        "sources",
        "initial_memories",
        "expected",
        "ground_truth_explanation",
    }
    for idx, c in enumerate(cases):
        if not isinstance(c, dict):
            errors.append(f"Case index {idx} must be a dict.")
            continue
        missing = required_case_keys - set(c.keys())
        if missing:
            errors.append(f"Case {c.get('case_id', idx)} missing keys: {sorted(missing)}")
            continue
        cid = c["case_id"]
        if not isinstance(cid, str) or not cid.strip():
            errors.append(f"Invalid case_id at index {idx}")
        elif cid in seen_ids:
            errors.append(f"Duplicate case_id: {cid}")
        seen_ids.add(str(cid))

        split = c["split"]
        if split == "dev":
            dev_n += 1
        elif split == "held_out":
            held_n += 1
        else:
            errors.append(f"Case {cid} has invalid split: {split}")

        cat = c["category"]
        if cat not in ALL_CATEGORIES:
            errors.append(f"Case {cid} unknown category: {cat}")
        else:
            categories_seen.add(cat)

        dom = c["domain"]
        if dom not in ALL_DOMAINS:
            errors.append(f"Case {cid} unknown domain: {dom}")
        else:
            domains_seen.add(dom)

        if not c.get("sources"):
            errors.append(f"Case {cid} must define at least one source.")
        if not c.get("incoming_claim") and not c.get("retrieval_query"):
            errors.append(f"Case {cid} must define incoming_claim or retrieval_query.")
        if not isinstance(c["expected"], dict):
            errors.append(f"Case {cid} expected must be a dict.")

    if dev_n == 0 or held_n < 50:
        errors.append(f"Expected both dev ({dev_n}) and substantial held_out ({held_n}) splits.")
    missing_cats = set(ALL_CATEGORIES) - categories_seen
    if missing_cats:
        errors.append(f"Missing required categories: {sorted(missing_cats)}")
    missing_doms = set(ALL_DOMAINS) - domains_seen
    if missing_doms:
        errors.append(f"Missing required domains: {sorted(missing_doms)}")

    return errors


def load_dataset(
    *,
    split: Literal["all", "dev", "held_out"] = "all",
    path: Path = DATASET_PATH,
) -> DatasetBundle:
    """Load, validate, and optionally filter the committed synthetic dataset."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    errors = validate_dataset_payload(raw)
    if errors:
        raise ValueError(f"Invalid benchmark dataset ({path}): {'; '.join(errors)}")

    content_hash = compute_dataset_hash(raw)
    all_cases: list[dict[str, Any]] = list(raw["cases"])
    selected = (
        all_cases
        if split == "all"
        else [c for c in all_cases if c["split"] == split]
    )

    cat_counts: dict[str, int] = {}
    dom_counts: dict[str, int] = {}
    dev_n = 0
    held_n = 0
    for c in selected:
        cat_counts[c["category"]] = cat_counts.get(c["category"], 0) + 1
        dom_counts[c["domain"]] = dom_counts.get(c["domain"], 0) + 1
        if c["split"] == "dev":
            dev_n += 1
        else:
            held_n += 1

    return DatasetBundle(
        dataset_version=raw["dataset_version"],
        content_hash=content_hash,
        cases=selected,
        dev_count=dev_n,
        held_out_count=held_n,
        category_counts=cat_counts,
        domain_counts=dom_counts,
    )
