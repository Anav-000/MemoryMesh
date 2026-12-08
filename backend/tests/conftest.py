"""Pytest fixtures for MemoryMesh backend tests."""

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.base import Base
from app.db.session import create_db_engine, create_session_factory, get_db
from app.main import create_app
import app.models  # noqa: F401


@pytest.fixture()
def db_session_factory(tmp_path: Path):
    """Create an isolated temporary SQLite database with Phase 1 schema tables."""
    db_file = tmp_path / "test_memorymesh.db"
    database_url = f"sqlite:///{db_file.as_posix()}"
    engine = create_db_engine(database_url)
    Base.metadata.create_all(bind=engine)
    session_factory = create_session_factory(engine)
    try:
        yield database_url, engine, session_factory
    finally:
        engine.dispose()


@pytest.fixture()
def test_client(db_session_factory) -> Generator[TestClient, None, None]:
    """Create a FastAPI TestClient wired to an isolated temporary SQLite database."""
    database_url, _engine, session_factory = db_session_factory

    settings = Settings(
        environment="test",
        database_url=database_url,
        cors_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    )

    def override_get_db() -> Generator:
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app = create_app(settings=settings)
    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as client:
        yield client

    app.dependency_overrides.clear()
