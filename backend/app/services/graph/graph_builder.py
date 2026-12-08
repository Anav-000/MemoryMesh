"""NetworkX-backed dynamic knowledge graph builder over persisted SQLite state."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

import networkx as nx
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import NotFoundError
from app.models.entity import Entity
from app.models.enums import MemoryStatus
from app.models.evidence import Evidence
from app.models.memory import MemoryFact
from app.models.relationship import MemoryRelationship
from app.services.graph.dependency_service import (
    collect_lineage_groups,
    resolve_logical_groups,
)


@dataclass(frozen=True, slots=True)
class GraphNodeData:
    id: str
    node_type: str
    label: str
    status: str | None
    entity_id: str | None
    entity_name: str | None
    predicate: str | None
    value: Any
    statement: str | None
    version_number: int | None
    version_group_id: str | None
    source_type: str | None
    trust_weight: float | None
    decision_type: str | None
    memory_id: str | None
    recorded_from: datetime | None
    recorded_to: datetime | None
    valid_from: datetime | None
    valid_to: datetime | None
    metadata: dict[str, Any]


@dataclass(frozen=True, slots=True)
class GraphEdgeData:
    id: str
    source: str
    target: str
    edge_type: str
    edge_origin: str
    relationship_id: str | None
    from_memory_id: str | None
    to_memory_id: str | None
    version_pinned: bool
    resolved_via: str | None
    rationale: str | None
    metadata: dict[str, Any]


@dataclass(frozen=True, slots=True)
class KnowledgeGraphResult:
    nodes: list[GraphNodeData]
    edges: list[GraphEdgeData]
    persisted_edge_count: int
    derived_edge_count: int
    relationship_type_counts: dict[str, int]
    status_counts: dict[str, int]
    truncated: bool


def _memory_node_id(mem: MemoryFact, include_historical: bool) -> str:
    return f"version:{mem.id}" if include_historical else f"memory:{mem.version_group_id}"


def _build_filtered_graph(
    db: Session,
    *,
    entity_id: UUID | None = None,
    status_filter: MemoryStatus | None = None,
    relationship_type: str | None = None,
    include_historical: bool = False,
    include_sources: bool = True,
    limit: int = 150,
    center_memory_id: UUID | None = None,
    depth: int = 2,
) -> KnowledgeGraphResult:
    res = resolve_logical_groups(db)
    all_memories = list(res.mem_by_id.values())

    if center_memory_id is not None and str(center_memory_id) not in res.mem_by_id:
        raise NotFoundError(
            f"Memory '{center_memory_id}' was not found.",
            code="memory_not_found",
        )

    # Candidate memory representations matching view mode
    if include_historical:
        selected_mems = list(all_memories)
    else:
        selected_mems = list(res.group_reps.values())

    if entity_id is not None:
        selected_mems = [m for m in selected_mems if m.entity_id == str(entity_id)]
    if status_filter is not None:
        selected_mems = [m for m in selected_mems if m.status == status_filter.value]

    # For bounded neighborhood query, expand from center memory across all relationships first
    if center_memory_id is not None:
        center_mem = res.mem_by_id[str(center_memory_id)]
        rel_nx = nx.Graph()
        for m in all_memories:
            rel_nx.add_node(_memory_node_id(m, include_historical))
        for rel in res.relationships:
            u_mem = res.mem_by_id.get(rel.from_memory_id)
            v_mem = res.mem_by_id.get(rel.to_memory_id)
            if u_mem and v_mem:
                u = _memory_node_id(u_mem, include_historical)
                v = _memory_node_id(v_mem, include_historical)
                if u != v:
                    rel_nx.add_edge(u, v)
        center_nid = _memory_node_id(center_mem, include_historical)
        reachable_nids = set(nx.single_source_shortest_path_length(rel_nx, center_nid, cutoff=depth).keys())
        # Also include same-entity / version-group peers at depth 1
        same_group = {
            _memory_node_id(m, include_historical)
            for m in all_memories
            if m.version_group_id == center_mem.version_group_id
        }
        reachable_nids |= same_group
        selected_mems = [m for m in selected_mems if _memory_node_id(m, include_historical) in reachable_nids]

    selected_mems.sort(key=lambda m: (m.created_at, m.id))

    g = nx.MultiDiGraph()
    truncated = False
    included_mem_ids: set[str] = set()
    included_group_ids: set[str] = set()

    def _can_add_node(nid: str) -> bool:
        nonlocal truncated
        if g.has_node(nid):
            return True
        if g.number_of_nodes() >= limit:
            truncated = True
            return False
        return True

    # Add Memory nodes
    for mem in selected_mems:
        nid = _memory_node_id(mem, include_historical)
        if not _can_add_node(nid):
            break
        ent_name = mem.entity.canonical_name if mem.entity else "Unknown Entity"
        val_str = str(mem.value_json)
        if len(val_str) > 36:
            val_str = val_str[:33] + "..."
        g.add_node(
            nid,
            data=GraphNodeData(
                id=nid,
                node_type="memory_version" if include_historical else "memory",
                label=f"{ent_name} · {mem.normalized_predicate}: {val_str}",
                status=mem.status,
                entity_id=mem.entity_id,
                entity_name=ent_name,
                predicate=mem.normalized_predicate,
                value=mem.value_json,
                statement=mem.statement,
                version_number=mem.version_number,
                version_group_id=mem.version_group_id,
                source_type=None,
                trust_weight=None,
                decision_type=None,
                memory_id=mem.id,
                recorded_from=mem.recorded_from,
                recorded_to=mem.recorded_to,
                valid_from=mem.valid_from,
                valid_to=mem.valid_to,
                metadata={
                    "canonical_context_key": mem.canonical_context_key,
                    "confidence_score": mem.confidence_score,
                    "confidence_method": mem.confidence_method,
                },
            ),
        )
        included_mem_ids.add(mem.id)
        included_group_ids.add(mem.version_group_id)

    # Map every MemoryFact ID matching an included node cleanly
    mem_id_to_nid: dict[str, str] = {}
    for mem in selected_mems:
        nid = _memory_node_id(mem, include_historical)
        if g.has_node(nid):
            mem_id_to_nid[mem.id] = nid
    if not include_historical:
        # Non-historical logical nodes also represent prior versions in their version_group_id
        for mem in all_memories:
            if mem.version_group_id in included_group_ids and mem.id not in mem_id_to_nid:
                nid = f"memory:{mem.version_group_id}"
                if g.has_node(nid):
                    mem_id_to_nid[mem.id] = nid

    # Add Entity nodes + derived `belongs_to` edges (only when relationship_type filter allows)
    show_derived = relationship_type is None or relationship_type in ("belongs_to", "sourced_from")
    if show_derived:
        entities_seen: dict[str, Entity] = {}
        for mem in selected_mems:
            if mem.entity is not None:
                entities_seen[mem.entity.id] = mem.entity

        for eid in sorted(entities_seen):
            if relationship_type is not None and relationship_type != "belongs_to":
                break
            ent = entities_seen[eid]
            enid = f"entity:{ent.id}"
            if not _can_add_node(enid):
                continue
            g.add_node(
                enid,
                data=GraphNodeData(
                    id=enid,
                    node_type="entity",
                    label=f"{ent.canonical_name} ({ent.entity_type})",
                    status=None,
                    entity_id=ent.id,
                    entity_name=ent.canonical_name,
                    predicate=None,
                    value=None,
                    statement=None,
                    version_number=None,
                    version_group_id=None,
                    source_type=None,
                    trust_weight=None,
                    decision_type=None,
                    memory_id=None,
                    recorded_from=None,
                    recorded_to=None,
                    valid_from=None,
                    valid_to=None,
                    metadata={"entity_type": ent.entity_type},
                ),
            )
        if relationship_type is None or relationship_type == "belongs_to":
            for mem in selected_mems:
                mnid = mem_id_to_nid.get(mem.id)
                enid = f"entity:{mem.entity_id}"
                if mnid and g.has_node(mnid) and g.has_node(enid):
                    edge_id = f"derived:belongs_to:{mnid}->{enid}"
                    g.add_edge(
                        mnid,
                        enid,
                        data=GraphEdgeData(
                            id=edge_id,
                            source=mnid,
                            target=enid,
                            edge_type="belongs_to",
                            edge_origin="derived",
                            relationship_id=None,
                            from_memory_id=mem.id,
                            to_memory_id=None,
                            version_pinned=False,
                            resolved_via="foreign_key",
                            rationale=None,
                            metadata={},
                        ),
                    )

        # Source nodes + derived `sourced_from` edges
        if include_sources and (relationship_type is None or relationship_type == "sourced_from"):
            for mem in selected_mems:
                mnid = mem_id_to_nid.get(mem.id)
                if not mnid or not g.has_node(mnid):
                    continue
                for ev in mem.evidences or []:
                    if ev.source is None:
                        continue
                    snid = f"source:{ev.source.id}"
                    if not g.has_node(snid):
                        if not _can_add_node(snid):
                            continue
                        g.add_node(
                            snid,
                            data=GraphNodeData(
                                id=snid,
                                node_type="source",
                                label=f"{ev.source.name} (w={ev.source.trust_weight:.2f})",
                                status=None,
                                entity_id=None,
                                entity_name=None,
                                predicate=None,
                                value=None,
                                statement=ev.source.description,
                                version_number=None,
                                version_group_id=None,
                                source_type=ev.source.source_type,
                                trust_weight=ev.source.trust_weight,
                                decision_type=None,
                                memory_id=None,
                                recorded_from=None,
                                recorded_to=None,
                                valid_from=None,
                                valid_to=None,
                                metadata={"source_id": ev.source.id},
                            ),
                        )
                    edge_id = f"derived:sourced_from:{mnid}->{snid}"
                    if not any(
                        d.get("data") and d["data"].id == edge_id
                        for d in (g.get_edge_data(mnid, snid) or {}).values()
                    ):
                        g.add_edge(
                            mnid,
                            snid,
                            data=GraphEdgeData(
                                id=edge_id,
                                source=mnid,
                                target=snid,
                                edge_type="sourced_from",
                                edge_origin="derived",
                                relationship_id=None,
                                from_memory_id=mem.id,
                                to_memory_id=None,
                                version_pinned=False,
                                resolved_via="evidence_provenance",
                                rationale=ev.source_ref,
                                metadata={"source_type": ev.source.source_type},
                            ),
                        )

    # Persisted MemoryRelationship edges (only where BOTH endpoints exist in included graph -> ZERO dangling edges)
    for rel in res.relationships:
        if relationship_type is not None and rel.relationship_type != relationship_type:
            continue
        src_nid = mem_id_to_nid.get(rel.from_memory_id)
        dst_nid = mem_id_to_nid.get(rel.to_memory_id)
        via = "version_group" if not include_historical else "exact_version"

        # Resolve superseded targets logically in non-historical mode if unpinned
        if (
            not include_historical
            and rel.relationship_type == "depends_on"
            and not rel.version_pinned
            and src_nid
            and not dst_nid
        ):
            old_g = rel.to_version_group_id or res.mem_to_group.get(rel.to_memory_id)
            if old_g:
                for succ_g in collect_lineage_groups(res.superseded_by, old_g):
                    cand_nid = f"memory:{succ_g}"
                    if g.has_node(cand_nid):
                        dst_nid = cand_nid
                        via = "supersedes_successor"
                        break

        if not src_nid or not dst_nid or src_nid == dst_nid:
            continue
        if not (g.has_node(src_nid) and g.has_node(dst_nid)):
            continue

        edge_id = f"persisted:{rel.id}"
        g.add_edge(
            src_nid,
            dst_nid,
            data=GraphEdgeData(
                id=edge_id,
                source=src_nid,
                target=dst_nid,
                edge_type=rel.relationship_type,
                edge_origin="persisted",
                relationship_id=rel.id,
                from_memory_id=rel.from_memory_id,
                to_memory_id=rel.to_memory_id,
                version_pinned=rel.version_pinned,
                resolved_via="pinned_version" if rel.version_pinned else via,
                rationale=rel.rationale or rel.metadata_json.get("rationale"),
                metadata=dict(rel.metadata_json or {}),
            ),
        )

    nodes = sorted(
        (attrs["data"] for _, attrs in g.nodes(data=True)),
        key=lambda n: (n.node_type, n.id),
    )
    edges = sorted(
        (attrs["data"] for _, _, attrs in g.edges(data=True)),
        key=lambda e: (e.edge_origin, e.edge_type, e.id),
    )

    persisted_count = sum(1 for e in edges if e.edge_origin == "persisted")
    derived_count = sum(1 for e in edges if e.edge_origin == "derived")
    rel_counts: dict[str, int] = {}
    for e in edges:
        rel_counts[e.edge_type] = rel_counts.get(e.edge_type, 0) + 1
    status_counts: dict[str, int] = {}
    for n in nodes:
        if n.status:
            status_counts[n.status] = status_counts.get(n.status, 0) + 1

    return KnowledgeGraphResult(
        nodes=nodes,
        edges=edges,
        persisted_edge_count=persisted_count,
        derived_edge_count=derived_count,
        relationship_type_counts=rel_counts,
        status_counts=status_counts,
        truncated=truncated,
    )


def build_knowledge_graph(
    db: Session,
    *,
    entity_id: UUID | None = None,
    status_filter: MemoryStatus | None = None,
    relationship_type: str | None = None,
    include_historical: bool = False,
    include_sources: bool = True,
    limit: int = 150,
) -> KnowledgeGraphResult:
    """Build deterministic bounded knowledge graph over persisted database records."""
    return _build_filtered_graph(
        db,
        entity_id=entity_id,
        status_filter=status_filter,
        relationship_type=relationship_type,
        include_historical=include_historical,
        include_sources=include_sources,
        limit=limit,
    )


def build_memory_neighborhood(
    db: Session,
    *,
    memory_id: UUID,
    depth: int = 2,
    include_historical: bool = True,
    include_sources: bool = True,
    limit: int = 150,
) -> KnowledgeGraphResult:
    """Build bounded k-hop neighborhood around a specific memory fact."""
    return _build_filtered_graph(
        db,
        center_memory_id=memory_id,
        depth=depth,
        include_historical=include_historical,
        include_sources=include_sources,
        limit=limit,
    )
