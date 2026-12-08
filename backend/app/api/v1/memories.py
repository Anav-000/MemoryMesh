"""Memory ingestion, retrieval, temporal reasoning, reconciliation, and audit endpoints."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.api.v1.ai import get_model_registry
from app.core.config import Settings, get_settings
from app.core.exceptions import BadRequestError
from app.db.session import get_db
from app.models.enums import MemoryStatus
from app.schemas.analysis import ClaimAnalysisListResponse, ClaimAnalysisResponse
from app.schemas.common import ensure_aware_utc
from app.schemas.graph import MemoryDependenciesResponse
from app.schemas.health import ErrorResponse
from app.schemas.memory import (
    MemoryEvidenceListResponse,
    MemoryFactResponse,
    MemoryIngestRequest,
    MemoryIngestResponse,
    MemoryListResponse,
    MemoryRelationshipListResponse,
)
from app.schemas.reconciliation import (
    MemoryRetrieveRequest,
    MemoryRetrieveResponse,
    MemoryVersionLineageItem,
    MemoryVersionLineageResponse,
    ReconcilePreviewRequest,
    ReconciliationDecisionResponse,
    RetrievedMemoryHitResponse,
    TemporalMemoryItem,
    TemporalQueryRequest,
    TemporalQueryResponse,
)
from app.services.ai.analysis_service import (
    analyze_memory_claim_sync,
    list_analyses_for_memory,
)
from app.services.ai.model_registry import ModelRegistry
from app.services.graph.dependency_service import get_memory_dependencies
from app.services.ingestion_service import ingest_memory_claim
from app.services.mappers import (
    to_analysis_response,
    to_decision_response,
    to_dependency_edge_response,
    to_evidence_response,
    to_memory_response,
    to_relationship_response,
)
from app.services.memory_query_service import (
    get_memory_by_id,
    get_memory_evidence,
    get_memory_relationships,
    list_memories,
)
from app.services.reconciliation.service import preview_reconciliation_decision
from app.services.retrieval.context_retrieval import retrieve_context_aware_memories
from app.services.retrieval.temporal_query import (
    get_memory_version_lineage,
    query_temporal_memories,
)

router = APIRouter(prefix="/memories", tags=["Memories"])


def _resolve_settings(request: Request) -> Settings:
    app_settings = getattr(request.app.state, "settings", None)
    return app_settings if isinstance(app_settings, Settings) else get_settings()


@router.post(
    "/ingest",
    response_model=MemoryIngestResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        200: {"model": MemoryIngestResponse, "description": "Idempotent replay"},
        404: {"model": ErrorResponse, "description": "Referenced source not found"},
        409: {"model": ErrorResponse, "description": "Idempotency key conflict"},
    },
    summary="Ingest structured memory claim",
)
def ingest_memory(
    request: Request,
    response: Response,
    payload: MemoryIngestRequest,
    idempotency_key_header: str | None = Header(
        default=None, alias="Idempotency-Key", min_length=1, max_length=128
    ),
    db: Session = Depends(get_db),
) -> MemoryIngestResponse:
    if (
        idempotency_key_header is not None
        and payload.idempotency_key is not None
        and idempotency_key_header.strip() != payload.idempotency_key
    ):
        raise BadRequestError(
            "Idempotency-Key header does not match payload.idempotency_key.",
            code="idempotency_key_mismatch",
        )

    effective_header_key = (
        idempotency_key_header.strip() if idempotency_key_header is not None else None
    )
    request_id = getattr(request.state, "request_id", None)
    result = ingest_memory_claim(
        db,
        payload,
        idempotency_key=effective_header_key,
        request_id=request_id,
    )
    if result.idempotent_replay:
        response.status_code = status.HTTP_200_OK
    return result


# Static Phase 3 retrieval & temporal routes MUST precede /{memory_id}
@router.post(
    "/retrieve",
    response_model=MemoryRetrieveResponse,
    status_code=status.HTTP_200_OK,
    summary="Context-aware, bitemporal semantic retrieval",
    description=(
        "Retrieves authoritative memories matching context, valid_at, and known_at. "
        "Excludes pending and quarantined claims from authoritative results and "
        "surfaces disputed memories separately. Falls back to structured matching if ML models are unavailable."
    ),
)
async def retrieve_memories(
    payload: MemoryRetrieveRequest,
    db: Session = Depends(get_db),
    registry: ModelRegistry = Depends(get_model_registry),
    settings: Settings = Depends(_resolve_settings),
) -> MemoryRetrieveResponse:
    res = await retrieve_context_aware_memories(
        db,
        query_text=payload.query_text,
        entity_name=payload.entity_name,
        predicate=payload.predicate,
        context=payload.context,
        valid_at=payload.valid_at,
        known_at=payload.known_at,
        include_disputed=payload.include_disputed,
        limit=payload.limit,
        registry=registry,
        settings=settings,
    )
    return MemoryRetrieveResponse(
        retrieval_mode=res.retrieval_mode,
        valid_at=res.valid_at,
        known_at=res.known_at,
        items=[
            RetrievedMemoryHitResponse(
                memory=to_memory_response(hit.memory),
                evidences=[to_evidence_response(ev) for ev in (hit.memory.evidences or [])],
                semantic_similarity=hit.semantic_similarity,
                context_relationship=hit.context_relationship,
                retrieval_reason=hit.retrieval_reason,
            )
            for hit in res.items
        ],
        disputed_items=[
            RetrievedMemoryHitResponse(
                memory=to_memory_response(hit.memory),
                evidences=[to_evidence_response(ev) for ev in (hit.memory.evidences or [])],
                semantic_similarity=hit.semantic_similarity,
                context_relationship=hit.context_relationship,
                retrieval_reason=hit.retrieval_reason,
            )
            for hit in res.disputed_items
        ],
        excluded_counts=res.excluded_counts,
    )


def _build_temporal_response(res) -> TemporalQueryResponse:
    return TemporalQueryResponse(
        outcome_state=res.outcome_state,
        valid_at=res.valid_at,
        known_at=res.known_at,
        items=[
            TemporalMemoryItem(
                memory=to_memory_response(mem),
                evidences=[to_evidence_response(ev) for ev in (mem.evidences or [])],
                decision_references=[
                    UUID(did) for did in res.decision_refs_by_memory.get(mem.id, [])
                ],
            )
            for mem in res.authoritative_items
        ],
        disputed_items=[
            TemporalMemoryItem(
                memory=to_memory_response(mem),
                evidences=[to_evidence_response(ev) for ev in (mem.evidences or [])],
                decision_references=[
                    UUID(did) for did in res.decision_refs_by_memory.get(mem.id, [])
                ],
            )
            for mem in res.disputed_items
        ],
        conflicts=res.conflicts,
        total_authoritative=res.total_authoritative,
        total_disputed=res.total_disputed,
    )


@router.post(
    "/temporal",
    response_model=TemporalQueryResponse,
    status_code=status.HTTP_200_OK,
    summary="Bitemporal Memory Time Machine query (POST)",
)
def query_temporal_post(
    payload: TemporalQueryRequest,
    db: Session = Depends(get_db),
) -> TemporalQueryResponse:
    res = query_temporal_memories(
        db,
        entity_id=payload.entity_id,
        entity_name=payload.entity_name,
        predicate=payload.predicate,
        context=payload.context,
        valid_at=payload.valid_at,
        known_at=payload.known_at,
        include_disputed=payload.include_disputed,
        limit=payload.limit,
        offset=payload.offset,
    )
    return _build_temporal_response(res)


@router.get(
    "/temporal",
    response_model=TemporalQueryResponse,
    status_code=status.HTTP_200_OK,
    summary="Bitemporal Memory Time Machine query (GET)",
)
def query_temporal_get(
    entity_id: UUID | None = Query(default=None),
    entity_name: str | None = Query(default=None, max_length=255),
    predicate: str | None = Query(default=None, max_length=128),
    context: str | None = Query(default=None, max_length=2048),
    valid_at: datetime | None = Query(default=None),
    known_at: datetime | None = Query(default=None),
    include_disputed: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> TemporalQueryResponse:
    if valid_at is not None:
        try:
            valid_at = ensure_aware_utc(valid_at, "valid_at")
        except ValueError as exc:
            raise BadRequestError(str(exc), code="invalid_timestamp") from exc
    if known_at is not None:
        try:
            known_at = ensure_aware_utc(known_at, "known_at")
        except ValueError as exc:
            raise BadRequestError(str(exc), code="invalid_timestamp") from exc

    res = query_temporal_memories(
        db,
        entity_id=entity_id,
        entity_name=entity_name,
        predicate=predicate,
        context=context,
        valid_at=valid_at,
        known_at=known_at,
        include_disputed=include_disputed,
        limit=limit,
        offset=offset,
    )
    return _build_temporal_response(res)


@router.get(
    "",
    response_model=MemoryListResponse,
    status_code=status.HTTP_200_OK,
    summary="List memory facts with filters and deterministic pagination",
)
def get_memories(
    entity_id: UUID | None = Query(default=None),
    entity_name: str | None = Query(default=None, max_length=255),
    predicate: str | None = Query(default=None, max_length=128),
    status_filter: MemoryStatus | None = Query(default=None, alias="status"),
    context: str | None = Query(default=None, max_length=2048),
    context_key: str | None = Query(default=None, max_length=1024),
    source_id: UUID | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> MemoryListResponse:
    items, total, summary = list_memories(
        db,
        entity_id=entity_id,
        entity_name=entity_name,
        predicate=predicate,
        status=status_filter,
        context=context,
        context_key=context_key,
        source_id=source_id,
        limit=limit,
        offset=offset,
    )
    return MemoryListResponse(
        items=[to_memory_response(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
        summary=summary,
    )


@router.get(
    "/{memory_id}",
    response_model=MemoryFactResponse,
    status_code=status.HTTP_200_OK,
    responses={404: {"model": ErrorResponse, "description": "Memory not found"}},
    summary="Get memory fact details by ID",
)
def get_memory(
    memory_id: UUID,
    db: Session = Depends(get_db),
) -> MemoryFactResponse:
    memory = get_memory_by_id(db, memory_id)
    return to_memory_response(memory)


@router.get(
    "/{memory_id}/versions",
    response_model=MemoryVersionLineageResponse,
    status_code=status.HTTP_200_OK,
    responses={404: {"model": ErrorResponse, "description": "Memory not found"}},
    summary="Get version lineage across a memory's logical version_group_id",
)
def get_memory_versions(
    memory_id: UUID,
    db: Session = Depends(get_db),
) -> MemoryVersionLineageResponse:
    group_id, versions, refs = get_memory_version_lineage(db, memory_id)
    return MemoryVersionLineageResponse(
        memory_id=memory_id,
        version_group_id=UUID(group_id),
        versions=[
            MemoryVersionLineageItem(
                memory=to_memory_response(v),
                evidences=[to_evidence_response(ev) for ev in (v.evidences or [])],
                decision_references=[UUID(did) for did in refs.get(v.id, [])],
            )
            for v in versions
        ],
        total=len(versions),
    )


@router.get(
    "/{memory_id}/evidence",
    response_model=MemoryEvidenceListResponse,
    status_code=status.HTTP_200_OK,
    responses={404: {"model": ErrorResponse, "description": "Memory not found"}},
    summary="List preserved evidence for a memory fact",
)
def get_evidence_for_memory(
    memory_id: UUID,
    db: Session = Depends(get_db),
) -> MemoryEvidenceListResponse:
    evidences = get_memory_evidence(db, memory_id)
    return MemoryEvidenceListResponse(
        memory_id=memory_id,
        items=[to_evidence_response(ev) for ev in evidences],
        total=len(evidences),
    )


@router.get(
    "/{memory_id}/relationships",
    response_model=MemoryRelationshipListResponse,
    status_code=status.HTTP_200_OK,
    responses={404: {"model": ErrorResponse, "description": "Memory not found"}},
    summary="List incoming and outgoing relationships for a memory fact",
)
def get_relationships_for_memory(
    memory_id: UUID,
    db: Session = Depends(get_db),
) -> MemoryRelationshipListResponse:
    outgoing, incoming = get_memory_relationships(db, memory_id)
    return MemoryRelationshipListResponse(
        memory_id=memory_id,
        outgoing=[to_relationship_response(rel) for rel in outgoing],
        incoming=[to_relationship_response(rel) for rel in incoming],
        total=len(outgoing) + len(incoming),
    )


@router.get(
    "/{memory_id}/dependencies",
    response_model=MemoryDependenciesResponse,
    status_code=status.HTTP_200_OK,
    responses={404: {"model": ErrorResponse, "description": "Memory not found"}},
    summary="List version-aware prerequisites and dependents for a memory",
)
def get_dependencies_for_memory(
    memory_id: UUID,
    db: Session = Depends(get_db),
) -> MemoryDependenciesResponse:
    target, prereqs, deps = get_memory_dependencies(db, memory_id)
    prereq_items = [to_dependency_edge_response(e) for e in prereqs]
    dep_items = [to_dependency_edge_response(e) for e in deps]
    return MemoryDependenciesResponse(
        memory=to_memory_response(target),
        prerequisites=prereq_items,
        dependents=dep_items,
        total_prerequisites=len(prereq_items),
        total_dependents=len(dep_items),
    )


@router.post(
    "/{memory_id}/analyze",
    response_model=ClaimAnalysisResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        404: {"model": ErrorResponse, "description": "Memory not found"},
        503: {"model": ErrorResponse, "description": "Local AI models unavailable"},
    },
    summary="Analyze a stored memory claim against candidate memories",
)
async def analyze_memory(
    request: Request,
    memory_id: UUID,
    db: Session = Depends(get_db),
    registry: ModelRegistry = Depends(get_model_registry),
) -> ClaimAnalysisResponse:
    resolved_settings = _resolve_settings(request)
    request_id = getattr(request.state, "request_id", None)

    analysis = await registry.run_in_inference_pool(
        analyze_memory_claim_sync,
        db,
        memory_id=memory_id,
        registry=registry,
        settings=resolved_settings,
        request_id=request_id,
    )
    return to_analysis_response(analysis)


@router.get(
    "/{memory_id}/analyses",
    response_model=ClaimAnalysisListResponse,
    status_code=status.HTTP_200_OK,
    responses={404: {"model": ErrorResponse, "description": "Memory not found"}},
    summary="List persisted Phase 2 analysis history for a memory fact",
)
def get_memory_analyses(
    memory_id: UUID,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> ClaimAnalysisListResponse:
    items, total = list_analyses_for_memory(db, memory_id, limit=limit, offset=offset)
    return ClaimAnalysisListResponse(
        memory_id=memory_id,
        items=[to_analysis_response(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/{memory_id}/reconcile/preview",
    response_model=ReconciliationDecisionResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        404: {"model": ErrorResponse, "description": "Memory or analysis not found"},
        409: {"model": ErrorResponse, "description": "Analysis or memory state is stale"},
    },
    summary="Generate a non-mutating reconciliation decision preview",
)
def reconcile_preview(
    request: Request,
    memory_id: UUID,
    payload: ReconcilePreviewRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(_resolve_settings),
) -> ReconciliationDecisionResponse:
    request_id = getattr(request.state, "request_id", None)
    decision = preview_reconciliation_decision(
        db,
        memory_id=memory_id,
        analysis_id=payload.analysis_id,
        settings=settings,
        request_id=request_id,
    )
    return to_decision_response(decision)
