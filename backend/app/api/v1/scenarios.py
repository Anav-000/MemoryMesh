"""Conflict Arena guided synthetic scenario catalog and isolated setup routes."""

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.api.v1.ai import _resolve_settings, get_model_registry
from app.core.config import Settings
from app.db.session import get_db
from app.schemas.health import ErrorResponse
from app.schemas.scenarios import (
    ScenarioCatalogResponse,
    ScenarioInitializeResponse,
)
from app.services.ai.model_registry import ModelRegistry
from app.services.scenario_service import (
    initialize_scenario_sync,
    list_scenario_catalog,
)

router = APIRouter(prefix="/scenarios", tags=["Conflict Arena"])


@router.get(
    "",
    response_model=ScenarioCatalogResponse,
    status_code=status.HTTP_200_OK,
    summary="List guided synthetic scenarios available in Conflict Arena",
)
def get_scenarios() -> ScenarioCatalogResponse:
    return ScenarioCatalogResponse(items=list_scenario_catalog())


@router.post(
    "/{scenario_id}/initialize",
    response_model=ScenarioInitializeResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        404: {"model": ErrorResponse, "description": "Scenario not found"},
        503: {"model": ErrorResponse, "description": "Local AI models unavailable"},
    },
    summary="Initialize an isolated synthetic Conflict Arena scenario baseline",
)
async def initialize_scenario(
    request: Request,
    scenario_id: str,
    db: Session = Depends(get_db),
    registry: ModelRegistry = Depends(get_model_registry),
    settings: Settings = Depends(_resolve_settings),
) -> ScenarioInitializeResponse:
    request_id = getattr(request.state, "request_id", None)
    return await registry.run_in_inference_pool(
        initialize_scenario_sync,
        db,
        scenario_id=scenario_id,
        registry=registry,
        settings=settings,
        request_id=request_id,
    )
