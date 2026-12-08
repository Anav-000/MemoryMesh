"""Pydantic schemas for Conflict Arena guided demonstration scenarios."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel

from app.schemas.memory import MemoryFactResponse
from app.schemas.source import SourceResponse


class ScenarioCatalogItemResponse(BaseModel):
    """Blueprint metadata for one guided synthetic scenario in Conflict Arena."""

    scenario_id: str
    code: str
    title: str
    category: str
    expected_decision: str
    summary: str
    what_to_watch: str


class ScenarioCatalogResponse(BaseModel):
    """List of available guided scenarios."""

    items: list[ScenarioCatalogItemResponse]


class ChallengerClaimDraftResponse(BaseModel):
    """Pre-filled un-ingested challenger claim for the user to inspect and submit."""

    entity_name: str
    entity_type: str
    predicate: str
    value: Any
    statement: str
    context: dict[str, Any]
    valid_from: datetime
    valid_to: datetime | None = None
    source_id: str
    original_text: str
    source_ref: str | None = None
    source_event_at: datetime | None = None
    natural_language_example: str


class ScenarioInitializeResponse(BaseModel):
    """Result of initializing isolated synthetic baselines via real backend operations."""

    scenario_id: str
    code: str
    title: str
    expected_decision: str
    run_tag: str
    synthetic_disclaimer: str
    pre_upgrade_timestamp: datetime
    sources: list[SourceResponse]
    baseline_memories: list[MemoryFactResponse]
    dependent_memories: list[MemoryFactResponse]
    challenger_claim: ChallengerClaimDraftResponse
