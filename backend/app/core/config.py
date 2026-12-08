"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
DEFAULT_SQLITE_PATH = BACKEND_DIR / "data" / "memorymesh.db"
DEFAULT_MODEL_CACHE_DIR = BACKEND_DIR / ".model_cache"


class Settings(BaseSettings):
    """Typed runtime settings for MemoryMesh backend."""

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "MemoryMesh"
    app_version: str = "1.0.0"
    environment: Literal["development", "test", "production"] = "development"
    debug: bool = False

    host: str = "127.0.0.1"
    port: int = 8000
    api_v1_prefix: str = "/api/v1"

    database_url: str = Field(
        default=f"sqlite:///{DEFAULT_SQLITE_PATH.as_posix()}"
    )
    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://127.0.0.1:5173",
            "http://localhost:5173",
        ]
    )
    log_level: str = "INFO"

    # Phase 2 Local AI / NLP Settings
    model_cache_dir: str = Field(default=DEFAULT_MODEL_CACHE_DIR.as_posix())
    embedding_model_id: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_model_revision: str | None = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
    nli_model_id: str = "cross-encoder/nli-deberta-v3-small"
    nli_model_revision: str | None = "fa2804872c3b4bd748f38c0185cc85775361e735"
    ai_offline_only: bool = True
    ai_max_input_chars: int = Field(default=2000, ge=128, le=10000)
    ai_max_candidates: int = Field(default=10, ge=1, le=50)
    ai_semantic_threshold: float = Field(default=0.45, ge=0.0, le=1.0)
    ai_inference_concurrency: int = Field(default=2, ge=1, le=8)
    ai_analysis_config_version: str = "phase2-v1.0.0"

    # Phase 3 Reconciliation Policy Settings
    reconciliation_policy_version: str = "reconciliation-v1.0.0"
    reconciliation_min_admit_trust: float = Field(default=0.50, ge=0.0, le=1.0)
    reconciliation_min_replace_trust: float = Field(default=0.65, ge=0.0, le=1.0)
    reconciliation_min_replace_evidence: float = Field(default=0.55, ge=0.0, le=1.0)
    reconciliation_reject_trust_ceiling: float = Field(default=0.45, ge=0.0, le=1.0)
    reconciliation_dispute_margin: float = Field(default=0.15, ge=0.0, le=1.0)

    # Phase 4 Graph & Dependency Impact Analysis Settings
    impact_policy_version: str = "impact-v1.0.0"
    impact_max_depth: int = Field(default=8, ge=1, le=32)
    impact_max_nodes: int = Field(default=200, ge=1, le=2000)
    graph_default_node_limit: int = Field(default=150, ge=10, le=500)

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> list[str]:
        """Support either a JSON list or comma-separated origin string."""
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return []
            if stripped.startswith("["):
                import json

                parsed = json.loads(stripped)
                if not isinstance(parsed, list):
                    raise ValueError("CORS_ORIGINS JSON must be a list of strings")
                return [str(origin).strip() for origin in parsed if str(origin).strip()]
            return [origin.strip() for origin in stripped.split(",") if origin.strip()]
        if isinstance(value, list):
            return [str(origin).strip() for origin in value if str(origin).strip()]
        raise ValueError("CORS_ORIGINS must be a list or comma-separated string")

    @field_validator("api_v1_prefix")
    @classmethod
    def normalize_api_prefix(cls, value: str) -> str:
        """Ensure API prefix starts with '/' and has no trailing slash."""
        normalized = "/" + value.strip("/")
        return normalized if normalized != "/" else "/api/v1"


def ensure_sqlite_directory(database_url: str) -> None:
    """Create parent directory for file-backed SQLite databases if needed."""
    prefix = "sqlite:///"
    if not database_url.startswith(prefix):
        return
    raw_path = database_url[len(prefix) :]
    if not raw_path or raw_path == ":memory:" or raw_path.startswith("file::memory:"):
        return
    db_path = Path(raw_path)
    if not db_path.is_absolute():
        db_path = (BACKEND_DIR / db_path).resolve()
    db_path.parent.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
