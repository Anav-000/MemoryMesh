"""Phase 4 dynamic knowledge graph, dependency validation, and impact engine."""

from app.services.graph.dependency_service import (
    get_memory_dependencies,
    register_dependency,
)
from app.services.graph.graph_builder import (
    build_knowledge_graph,
    build_memory_neighborhood,
)
from app.services.graph.impact_service import (
    execute_reconciliation_impact_propagation,
    get_impact_report_by_id,
    list_impact_reports,
    list_outstanding_reviews,
    preview_dependency_impact,
    resolve_impact_review,
    should_decision_trigger_impact,
)

__all__ = [
    "build_knowledge_graph",
    "build_memory_neighborhood",
    "execute_reconciliation_impact_propagation",
    "get_impact_report_by_id",
    "get_memory_dependencies",
    "list_impact_reports",
    "list_outstanding_reviews",
    "preview_dependency_impact",
    "register_dependency",
    "resolve_impact_review",
    "should_decision_trigger_impact",
]
