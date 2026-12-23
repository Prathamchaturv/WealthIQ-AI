import os
import sys
from collections.abc import Generator
from pathlib import Path

import pytest
from dotenv import dotenv_values
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

# Set TEST_DATABASE_URL (in the environment or the project .env) to a
# dedicated, disposable PostgreSQL database: its tables are dropped and
# recreated for every test. Without it, tests use an in-memory SQLite database.
_env_file = dotenv_values(BACKEND_ROOT.parent / ".env")
_test_database_url = os.environ.get("TEST_DATABASE_URL") or _env_file.get("TEST_DATABASE_URL")
_app_database_url = os.environ.get("DATABASE_URL") or _env_file.get("DATABASE_URL")
if _test_database_url and _test_database_url == _app_database_url:
    raise RuntimeError(
        "TEST_DATABASE_URL must point to a separate database from DATABASE_URL; "
        "tests drop and recreate every table."
    )
os.environ["DATABASE_URL"] = _test_database_url or "sqlite://"
# The fixture builds the schema itself, so skip Alembic at app startup.
os.environ["DATABASE_AUTO_MIGRATE"] = "false"
os.environ["JWT_SECRET_KEY"] = "test-only-secret-key-that-is-at-least-32-characters"
os.environ["AUTH_COOKIE_SECURE"] = "false"
os.environ["REMINDER_SCHEDULER_ENABLED"] = "false"
os.environ["CORS_ORIGINS"] = (
    '["http://localhost:5173","http://127.0.0.1:5173"]'
)

from app.db.base import Base
from app.db.session import SessionLocal, engine, get_db
from app.main import app


@pytest.fixture
def client() -> Generator[TestClient, None, None]:
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db() -> Generator[Session, None, None]:
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
