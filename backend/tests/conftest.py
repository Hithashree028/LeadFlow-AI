"""Isolated pytest fixtures with temporary SQLite database per test."""

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings
from app.database import create_db_engine, get_db, init_db
from app.main import create_app


@pytest.fixture(autouse=True)
def _isolated_settings(monkeypatch):
    """Isolate deterministic tests from developer backend/.env API keys unless explicitly overridden."""
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("LLM_RETRY_BASE_DELAY_SECONDS", "0.0")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture()
def test_db(tmp_path):
    db_file = tmp_path / "test_leadflow.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(engine)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()
        engine.dispose()


@pytest.fixture()
def api_client(tmp_path):
    db_file = tmp_path / "test_api_leadflow.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(engine)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    app = create_app()

    def _override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()
    engine.dispose()
