"""Version-aware memory dependency registration, validation, and resolution."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import networkx as nx
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.db.session import sqlite_write_lock
from app.models.audit_event import AuditEvent
from app.models.enums import RelationshipType
from app.models.evidence import Evidence
from app.models.memory import MemoryFact
from app.models.relationship import MemoryRelationship
from app.services.version_helpers import load_memory_full


@dataclass(frozen=True, slots=True)
class LogicalGroupResolution:
    """Resolved snapshot of current logical group representatives and supersedes lineage."""

    group_reps: dict[str, MemoryFact]
    mem_by_id: dict[str, MemoryFact]
    mem_to_group: dict[str, str]
    superseded_by: dict[str, list[str]]  # old_group -> [new_group, ...]
    supersedes_ancestors: dict[str, list[str]]  # new_group -> [old_group, ...]
    relationships: list[MemoryRelationship]


def resolve_logical_groups(db: Session) -> LogicalGroupResolution:
    """Load MemoryFact versions and build deterministic group & supersedes maps."""
    memories = list(
        db.scalars(
            select(MemoryFact)
            .options(
                selectinload(MemoryFact.entity),
                selectinload(MemoryFact.evidences).selectinload(Evidence.source),
            )
            .order_by(MemoryFact.version_number.asc(), MemoryFact.created_at.asc(), MemoryFact.id.asc())
        ).all()
    )
    mem_by_id: dict[str, MemoryFact] = {m.id: m for m in memories}
    mem_to_group: dict[str, str] = {m.id: m.version_group_id for m in memories}

    group_reps: dict[str, MemoryFact] = {}
    for mem in memories:
        existing = group_reps.get(mem.version_group_id)
        if existing is None:
            group_reps[mem.version_group_id] = mem
            continue
        # Prefer open transaction-time record (`recorded_to is None`), then highest version_number
        existing_open = existing.recorded_to is None
        mem_open = mem.recorded_to is None
        if (mem_open and not existing_open) or (
            mem_open == existing_open and mem.version_number >= existing.version_number
        ):
            group_reps[mem.version_group_id] = mem

    relationships = list(
        db.scalars(
            select(MemoryRelationship).order_by(
                MemoryRelationship.created_at.asc(), MemoryRelationship.id.asc()
            )
        ).all()
    )

    superseded_by: dict[str, list[str]] = {}
    supersedes_ancestors: dict[str, list[str]] = {}
    for rel in relationships:
        if rel.relationship_type != RelationshipType.SUPERSEDES.value:
            continue
        new_g = rel.from_version_group_id or mem_to_group.get(rel.from_memory_id)
        old_g = rel.to_version_group_id or mem_to_group.get(rel.to_memory_id)
        if new_g and old_g and new_g != old_g:
            superseded_by.setdefault(old_g, [])
            if new_g not in superseded_by[old_g]:
                superseded_by[old_g].append(new_g)
            supersedes_ancestors.setdefault(new_g, [])
            if old_g not in supersedes_ancestors[new_g]:
                supersedes_ancestors[new_g].append(old_g)

    return LogicalGroupResolution(
        group_reps=group_reps,
        mem_by_id=mem_by_id,
        mem_to_group=mem_to_group,
        superseded_by=superseded_by,
        supersedes_ancestors=supersedes_ancestors,
        relationships=relationships,
    )


def collect_lineage_groups(
    adjacency: dict[str, list[str]], start_group: str
) -> list[str]:
    """Return bounded reachable predecessor/successor group IDs (cycle-safe)."""
    visited = {start_group}
    queue: deque[str] = deque([start_group])
    result: list[str] = []
    while queue:
        cur = queue.popleft()
        for nxt in sorted(adjacency.get(cur, [])):
            if nxt in visited:
                continue
            visited.add(nxt)
            result.append(nxt)
            queue.append(nxt)
    return result


def register_dependency(
    db: Session,
    *,
    dependent_memory_id: UUID,
    prerequisite_memory_id: UUID,
    version_pinned: bool = False,
    rationale: str | None = None,
    metadata: dict[str, Any] | None = None,
    request_id: str | None = None,
) -> tuple[MemoryRelationship, MemoryFact, MemoryFact]:
    """Validate and register `dependent depends_on prerequisite` atomically."""
    with sqlite_write_lock(db):
        return _register_dependency_tx(
            db,
            dependent_memory_id=dependent_memory_id,
            prerequisite_memory_id=prerequisite_memory_id,
            version_pinned=version_pinned,
            rationale=rationale,
            metadata=metadata,
            request_id=request_id,
        )


def _register_dependency_tx(
    db: Session,
    *,
    dependent_memory_id: UUID,
    prerequisite_memory_id: UUID,
    version_pinned: bool = False,
    rationale: str | None = None,
    metadata: dict[str, Any] | None = None,
    request_id: str | None = None,
) -> tuple[MemoryRelationship, MemoryFact, MemoryFact]:
    dep_mem = load_memory_full(db, str(dependent_memory_id))
    if dep_mem is None:
        raise NotFoundError(
            f"Dependent memory '{dependent_memory_id}' was not found.",
            code="memory_not_found",
        )
    prereq_mem = load_memory_full(db, str(prerequisite_memory_id))
    if prereq_mem is None:
        raise NotFoundError(
            f"Prerequisite memory '{prerequisite_memory_id}' was not found.",
            code="memory_not_found",
        )

    if dep_mem.id == prereq_mem.id or dep_mem.version_group_id == prereq_mem.version_group_id:
        raise BadRequestError(
            "A memory (or logical memory version group) cannot depend on itself.",
            code="self_dependency_rejected",
        )

    dep_group = dep_mem.version_group_id
    prereq_group = prereq_mem.version_group_id

    # Duplicate checks (exact edge + logical group level when unpinned)
    existing_rels = list(
        db.scalars(
            select(MemoryRelationship).where(
                MemoryRelationship.relationship_type == RelationshipType.DEPENDS_ON.value
            )
        ).all()
    )
    res = resolve_logical_groups(db)
    for rel in existing_rels:
        rel_from_g = rel.from_version_group_id or res.mem_to_group.get(rel.from_memory_id)
        rel_to_g = rel.to_version_group_id or res.mem_to_group.get(rel.to_memory_id)
        if version_pinned:
            if rel.from_memory_id == dep_mem.id and rel.to_memory_id == prereq_mem.id:
                raise ConflictError(
                    "Identical version-pinned dependency already exists.",
                    code="duplicate_dependency",
                )
        else:
            if (
                rel_from_g == dep_group
                and rel_to_g == prereq_group
                and not rel.version_pinned
            ):
                raise ConflictError(
                    f"Logical dependency from group '{dep_group}' to '{prereq_group}' already exists.",
                    code="duplicate_dependency",
                )

    # Reject accidental cycle creation via NetworkX DAG check (dependent -> prerequisite)
    dep_dag = nx.DiGraph()
    for rel in existing_rels:
        from_g = rel.from_version_group_id or res.mem_to_group.get(rel.from_memory_id)
        to_g = rel.to_version_group_id or res.mem_to_group.get(rel.to_memory_id)
        if from_g and to_g:
            dep_dag.add_edge(from_g, to_g)
    if dep_dag.has_node(prereq_group) and dep_dag.has_node(dep_group) and nx.has_path(dep_dag, prereq_group, dep_group):
        raise ConflictError(
            f"Adding dependency '{dep_mem.id} depends_on {prereq_mem.id}' would create a dependency cycle.",
            code="dependency_cycle_rejected",
            details={
                "dependent_group_id": dep_group,
                "prerequisite_group_id": prereq_group,
            },
        )

    now = datetime.now(UTC)
    clean_meta = dict(metadata or {})
    if rationale:
        clean_meta.setdefault("rationale", rationale)
    clean_meta["version_pinned"] = version_pinned

    rel = MemoryRelationship(
        from_memory_id=dep_mem.id,
        to_memory_id=prereq_mem.id,
        relationship_type=RelationshipType.DEPENDS_ON.value,
        from_version_group_id=dep_group,
        to_version_group_id=prereq_group,
        version_pinned=version_pinned,
        rationale=rationale,
        created_at=now,
        metadata_json=clean_meta,
    )
    try:
        db.add(rel)
        db.flush()
        db.add(
            AuditEvent(
                event_type="dependency_registered",
                memory_id=dep_mem.id,
                request_id=request_id,
                created_at=now,
                event_data={
                    "relationship_id": rel.id,
                    "dependent_memory_id": dep_mem.id,
                    "prerequisite_memory_id": prereq_mem.id,
                    "from_version_group_id": dep_group,
                    "to_version_group_id": prereq_group,
                    "version_pinned": version_pinned,
                    "rationale": rationale,
                },
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    db.refresh(rel)
    return rel, dep_mem, prereq_mem


@dataclass(frozen=True, slots=True)
class ResolvedDependencyEntry:
    relationship: MemoryRelationship
    related_memory: MemoryFact
    resolved_via: str


def get_memory_dependencies(
    db: Session, memory_id: UUID
) -> tuple[MemoryFact, list[ResolvedDependencyEntry], list[ResolvedDependencyEntry]]:
    """Return resolved prerequisites and dependents for a memory across version lineage."""
    res = resolve_logical_groups(db)
    target = res.mem_by_id.get(str(memory_id))
    if target is None:
        raise NotFoundError(
            f"Memory '{memory_id}' was not found.",
            code="memory_not_found",
        )

    target_group = target.version_group_id
    ancestor_groups = set(collect_lineage_groups(res.supersedes_ancestors, target_group))
    prereq_entries: list[ResolvedDependencyEntry] = []
    dep_entries: list[ResolvedDependencyEntry] = []

    for rel in res.relationships:
        if rel.relationship_type != RelationshipType.DEPENDS_ON.value:
            continue
        from_g = rel.from_version_group_id or res.mem_to_group.get(rel.from_memory_id)
        to_g = rel.to_version_group_id or res.mem_to_group.get(rel.to_memory_id)
        if not from_g or not to_g:
            continue

        # Target depends_on prerequisite
        if (rel.version_pinned and rel.from_memory_id == target.id) or (
            not rel.version_pinned and from_g == target_group
        ):
            # Resolve latest successor if unpinned prerequisite was superseded
            if rel.version_pinned:
                rep = res.mem_by_id.get(rel.to_memory_id)
                via = "pinned_version"
            else:
                succs = collect_lineage_groups(res.superseded_by, to_g)
                resolved_group = succs[-1] if succs else to_g
                rep = res.group_reps.get(resolved_group) or res.mem_by_id.get(rel.to_memory_id)
                via = "supersedes_successor" if succs else "version_group"
            if rep is not None:
                prereq_entries.append(ResolvedDependencyEntry(rel, rep, via))

        # Dependent relies on target (directly or because target superseded its prerequisite)
        if rel.version_pinned:
            if rel.to_memory_id == target.id:
                rep = res.mem_by_id.get(rel.from_memory_id)
                if rep is not None:
                    dep_entries.append(ResolvedDependencyEntry(rel, rep, "pinned_version"))
        else:
            if to_g == target_group:
                rep = res.group_reps.get(from_g) or res.mem_by_id.get(rel.from_memory_id)
                if rep is not None:
                    dep_entries.append(ResolvedDependencyEntry(rel, rep, "version_group"))
            elif to_g in ancestor_groups:
                rep = res.group_reps.get(from_g) or res.mem_by_id.get(rel.from_memory_id)
                if rep is not None:
                    dep_entries.append(
                        ResolvedDependencyEntry(rel, rep, "supersedes_successor")
                    )

    prereq_entries.sort(key=lambda e: (e.related_memory.id, e.relationship.id))
    dep_entries.sort(key=lambda e: (e.related_memory.id, e.relationship.id))
    return target, prereq_entries, dep_entries
