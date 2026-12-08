"""Dependency impact preview, persistent report history, and review resolution endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.models.enums import (
    ImpactItemReviewStatus,
    ImpactReportReviewStatus,
)
from app.schemas.graph import (
    ImpactPreviewRequest,
    ImpactPreviewResponse,
    ImpactReportListResponse,
    ImpactReportResponse,
    OutstandingReviewItemResponse,
    OutstandingReviewListResponse,
    ResolveImpactReviewRequest,
    ResolveImpactReviewResponse,
)
from app.schemas.health import ErrorResponse
from app.services.graph.impact_service import (
    get_current_statuses_by_group,
    get_impact_report_by_id,
    list_impact_reports,
    list_outstanding_reviews,
    preview_dependency_impact,
    resolve_impact_review,
)
from app.services.mappers import (
    to_impact_item_response,
    to_impact_preview_response,
    to_impact_report_response,
    to_memory_response,
)

router = APIRouter(prefix="/impact", tags=["Impact Analysis"])


def _resolve_settings(request: Request) -> Settings:
    app_settings = getattr(request.app.state, "settings", None)
    return app_settings if isinstance(app_settings, Settings) else get_settings()


@router.post(
    "/preview",
    response_model=ImpactPreviewResponse,
    status_code=status.HTTP_200_OK,
    responses={
        400: {"model": ErrorResponse, "description": "Invalid preview parameters"},
        404: {"model": ErrorResponse, "description": "Decision or memory not found"},
    },
    summary="Perform non-mutating dependency impact analysis",
)
def impact_preview(
    payload: ImpactPreviewRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(_resolve_settings),
) -> ImpactPreviewResponse:
    res = preview_dependency_impact(
        db,
        settings=settings,
        decision_id=payload.decision_id,
        memory_id=payload.memory_id,
        max_depth=payload.max_depth,
        max_nodes=payload.max_nodes,
    )
    return to_impact_preview_response(res)


@router.get(
    "/reports",
    response_model=ImpactReportListResponse,
    status_code=status.HTTP_200_OK,
    summary="List persisted reconciliation-triggered impact reports",
)
def get_impact_reports(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> ImpactReportListResponse:
    items, total = list_impact_reports(db, limit=limit, offset=offset)
    statuses_by_group = get_current_statuses_by_group(db, items)
    return ImpactReportListResponse(
        items=[
            to_impact_report_response(r, current_statuses_by_group=statuses_by_group)
            for r in items
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/reports/{report_id}",
    response_model=ImpactReportResponse,
    status_code=status.HTTP_200_OK,
    responses={404: {"model": ErrorResponse, "description": "Impact report not found"}},
    summary="Get full impact report and dependency paths by ID",
)
def get_impact_report(
    report_id: UUID,
    db: Session = Depends(get_db),
) -> ImpactReportResponse:
    report = get_impact_report_by_id(db, report_id)
    statuses_by_group = get_current_statuses_by_group(db, [report])
    return to_impact_report_response(report, current_statuses_by_group=statuses_by_group)


@router.get(
    "/reviews",
    response_model=OutstandingReviewListResponse,
    status_code=status.HTTP_200_OK,
    summary="List outstanding dependent memory reviews requiring revalidation",
)
def get_outstanding_reviews(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> OutstandingReviewListResponse:
    rows, total = list_outstanding_reviews(db, limit=limit, offset=offset)
    return OutstandingReviewListResponse(
        items=[
            OutstandingReviewItemResponse(
                report_id=UUID(report.id),
                report_created_at=report.created_at,
                trigger_decision_id=(
                    UUID(report.reconciliation_decision_id)
                    if report.reconciliation_decision_id
                    else None
                ),
                trigger_decision_type=report.trigger_decision_type,
                trigger_reason=report.trigger_reason,
                trigger_old_value=report.old_value_json,
                trigger_new_value=report.new_value_json,
                item=to_impact_item_response(item),
                current_memory=to_memory_response(cur_mem),
            )
            for report, item, cur_mem in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/reviews/{report_item_id}/resolve",
    response_model=ResolveImpactReviewResponse,
    status_code=status.HTTP_200_OK,
    responses={
        400: {"model": ErrorResponse, "description": "Missing reconciling evidence or confirmation"},
        404: {"model": ErrorResponse, "description": "Impact item not found"},
        409: {"model": ErrorResponse, "description": "Review already resolved or invalid status"},
    },
    summary="Resolve an impacted review with reconciled evidence or audited human confirmation",
)
def resolve_review_item(
    request: Request,
    report_item_id: UUID,
    payload: ResolveImpactReviewRequest,
    db: Session = Depends(get_db),
) -> ResolveImpactReviewResponse:
    request_id = getattr(request.state, "request_id", None)
    item, prev_mem, resolved_mem, audit = resolve_impact_review(
        db,
        report_item_id=report_item_id,
        review_outcome=payload.review_outcome,
        resolution_rationale=payload.resolution_rationale,
        reconciling_memory_id=payload.reconciling_memory_id,
        human_review_confirmed=payload.human_review_confirmed,
        request_id=request_id,
    )
    return ResolveImpactReviewResponse(
        report_item_id=UUID(item.id),
        previous_memory_id=UUID(prev_mem.id),
        resulting_memory=to_memory_response(resolved_mem),
        review_status=ImpactItemReviewStatus(item.review_status),
        report_review_status=ImpactReportReviewStatus(item.report.review_status),
        audit_event_id=UUID(audit.id),
    )
