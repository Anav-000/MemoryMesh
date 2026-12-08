"""Root API v1 router registration."""

from fastapi import APIRouter

from app.api.v1.ai import router as ai_router
from app.api.v1.audit import router as audit_router
from app.api.v1.benchmarks import router as benchmarks_router
from app.api.v1.decisions import router as decisions_router
from app.api.v1.dependencies import router as dependencies_router
from app.api.v1.entities import router as entities_router
from app.api.v1.graph import router as graph_router
from app.api.v1.health import router as health_router
from app.api.v1.impact import router as impact_router
from app.api.v1.memories import router as memories_router
from app.api.v1.overview import router as overview_router
from app.api.v1.scenarios import router as scenarios_router
from app.api.v1.sources import router as sources_router

api_v1_router = APIRouter()
api_v1_router.include_router(health_router)
api_v1_router.include_router(overview_router)
api_v1_router.include_router(scenarios_router)
api_v1_router.include_router(sources_router)
api_v1_router.include_router(entities_router)
api_v1_router.include_router(memories_router)
api_v1_router.include_router(decisions_router)
api_v1_router.include_router(graph_router)
api_v1_router.include_router(dependencies_router)
api_v1_router.include_router(impact_router)
api_v1_router.include_router(audit_router)
api_v1_router.include_router(benchmarks_router)
api_v1_router.include_router(ai_router)
