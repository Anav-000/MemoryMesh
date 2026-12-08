"""AI model diagnostics, stateless comparison, and persisted analysis lookup routes."""

from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.schemas.analysis import (
    AICompareRequest,
    AICompareResponse,
    AIStatusResponse,
    BidirectionalNLIResponse,
    ClaimAnalysisResponse,
    ModelSlotStatusResponse,
)
from app.schemas.health import ErrorResponse
from app.services.ai.analysis_service import get_analysis_by_id
from app.services.ai.embedding_service import cosine_similarity
from app.services.ai.model_registry import ModelRegistry
from app.services.ai.nli_service import evaluate_directional_nli
from app.services.mappers import to_analysis_response

router = APIRouter(tags=["AI Engine"])


def get_model_registry(request: Request) -> ModelRegistry:
    """Dependency resolving the app-scoped ModelRegistry (injectable in tests)."""
    registry = getattr(request.app.state, "model_registry", None)
    if isinstance(registry, ModelRegistry):
        return registry
    settings = getattr(request.app.state, "settings", None) or get_settings()
    registry = ModelRegistry(settings)
    request.app.state.model_registry = registry
    return registry


def _resolve_settings(request: Request) -> Settings:
    app_settings = getattr(request.app.state, "settings", None)
    return app_settings if isinstance(app_settings, Settings) else get_settings()


@router.get(
    "/ai/status",
    response_model=AIStatusResponse,
    status_code=status.HTTP_200_OK,
    summary="Inspect local AI model availability and configuration",
)
def get_ai_status(
    registry: ModelRegistry = Depends(get_model_registry),
    settings: Settings = Depends(_resolve_settings),
) -> AIStatusResponse:
    emb_status, nli_status = registry.get_status()
    ready = (emb_status.loaded or emb_status.cached_locally) and (
        nli_status.loaded or nli_status.cached_locally
    )
    return AIStatusResponse(
        ready=ready,
        offline_only=settings.ai_offline_only,
        analysis_config_version=settings.ai_analysis_config_version,
        max_input_chars=settings.ai_max_input_chars,
        max_candidates=settings.ai_max_candidates,
        semantic_threshold=settings.ai_semantic_threshold,
        inference_concurrency=settings.ai_inference_concurrency,
        embedding_model=ModelSlotStatusResponse(
            role=emb_status.role,
            model_id=emb_status.model_id,
            revision=emb_status.revision,
            loaded=emb_status.loaded,
            cached_locally=emb_status.cached_locally,
            offline_only=emb_status.offline_only,
            detail=emb_status.detail,
        ),
        nli_model=ModelSlotStatusResponse(
            role=nli_status.role,
            model_id=nli_status.model_id,
            revision=nli_status.revision,
            loaded=nli_status.loaded,
            cached_locally=nli_status.cached_locally,
            offline_only=nli_status.offline_only,
            detail=nli_status.detail,
        ),
    )


def _run_stateless_compare(
    payload: AICompareRequest,
    registry: ModelRegistry,
    settings: Settings,
) -> AICompareResponse:
    emb_backend, nli_backend = registry.ensure_models_ready(allow_download=False)
    emb_a = emb_backend.encode(
        payload.text_a, max_input_chars=settings.ai_max_input_chars
    )
    emb_b = emb_backend.encode(
        payload.text_b, max_input_chars=settings.ai_max_input_chars
    )
    similarity = cosine_similarity(emb_a.vector, emb_b.vector)
    nli = evaluate_directional_nli(
        existing_statement=payload.text_a,
        incoming_statement=payload.text_b,
        backend=nli_backend,
        settings=settings,
    )
    return AICompareResponse(
        text_a=payload.text_a,
        text_b=payload.text_b,
        semantic_similarity=similarity,
        embedding_model_id=emb_a.model_id,
        embedding_model_revision=emb_a.model_revision,
        embedding_truncated=emb_a.truncated or emb_b.truncated,
        nli=BidirectionalNLIResponse(
            forward={
                "premise": nli.forward.premise,
                "hypothesis": nli.forward.hypothesis,
                "predicted_label": nli.forward.predicted_label,
                "scores": nli.forward.scores,
                "raw_logits": nli.forward.raw_logits,
                "label_mapping": {str(k): v for k, v in nli.forward.label_mapping.items()},
                "model_id": nli.forward.model_id,
                "model_revision": nli.forward.model_revision,
                "latency_ms": nli.forward.latency_ms,
                "truncated": nli.forward.truncated,
                "truncation_detail": nli.forward.truncation_detail,
            },
            reverse={
                "premise": nli.reverse.premise,
                "hypothesis": nli.reverse.hypothesis,
                "predicted_label": nli.reverse.predicted_label,
                "scores": nli.reverse.scores,
                "raw_logits": nli.reverse.raw_logits,
                "label_mapping": {str(k): v for k, v in nli.reverse.label_mapping.items()},
                "model_id": nli.reverse.model_id,
                "model_revision": nli.reverse.model_revision,
                "latency_ms": nli.reverse.latency_ms,
                "truncated": nli.reverse.truncated,
                "truncation_detail": nli.reverse.truncation_detail,
            },
            mutual_entailment=nli.mutual_entailment,
            has_contradiction=nli.has_contradiction,
            total_latency_ms=nli.total_latency_ms,
        ),
    )


@router.post(
    "/ai/compare",
    response_model=AICompareResponse,
    status_code=status.HTTP_200_OK,
    responses={503: {"model": ErrorResponse, "description": "Local AI models unavailable"}},
    summary="Run stateless semantic similarity and bidirectional NLI on two texts",
    description="Does not modify or persist any stored memories.",
)
async def compare_texts(
    payload: AICompareRequest,
    registry: ModelRegistry = Depends(get_model_registry),
    settings: Settings = Depends(_resolve_settings),
) -> AICompareResponse:
    return await registry.run_in_inference_pool(
        _run_stateless_compare, payload, registry, settings
    )


@router.get(
    "/analyses/{analysis_id}",
    response_model=ClaimAnalysisResponse,
    status_code=status.HTTP_200_OK,
    responses={404: {"model": ErrorResponse, "description": "Analysis not found"}},
    summary="Retrieve a persisted Phase 2 claim analysis report by ID",
)
def get_analysis(
    analysis_id: UUID,
    db: Session = Depends(get_db),
) -> ClaimAnalysisResponse:
    analysis = get_analysis_by_id(db, analysis_id)
    return to_analysis_response(analysis)
