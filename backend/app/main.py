import asyncio
import logging
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.engine import make_url

from app.api.routers.alerts import router as alerts_router
from app.api.routers.auth import router as auth_router
from app.api.routers.categorization import router as categorization_router
from app.api.routers.finance import router as finance_router
from app.api.routers.forecasting import router as forecasting_router
from app.api.routers.health import router as health_router
from app.api.routers.insights import router as insights_router
from app.api.routers.planning import router as planning_router
from app.api.routers.providers import router as providers_router
from app.api.routers.twin import router as twin_router
from app.core.config import get_settings
from app.db.session import SessionLocal
from app.services.categorization.model import base_model
from app.services.reminders import run_reminder_cycle

settings = get_settings()
logger = logging.getLogger(__name__)


def _migrate_database() -> None:
    if not settings.database_auto_migrate:
        return
    database_url = make_url(settings.database_url)
    if database_url.get_backend_name() == "sqlite" and database_url.database in {
        None,
        "",
        ":memory:",
    }:
        return

    backend_root = Path(__file__).resolve().parents[1]
    migration_config = Config(str(backend_root / "alembic.ini"))
    command.upgrade(migration_config, "head")


def _warm_categorization_model() -> None:
    try:
        base_model()
    except Exception:
        logger.exception("Training the categorization model failed")


def _run_reminder_cycle() -> None:
    with SessionLocal() as db:
        run_reminder_cycle(db)


async def _reminder_scheduler() -> None:
    while True:
        try:
            await asyncio.to_thread(_run_reminder_cycle)
        except Exception:
            logger.exception("Scheduled financial reminder cycle failed")
        await asyncio.sleep(settings.reminder_scheduler_interval_seconds)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    await asyncio.to_thread(_migrate_database)
    threading.Thread(target=_warm_categorization_model, daemon=True).start()
    scheduler_task = (
        asyncio.create_task(_reminder_scheduler())
        if settings.reminder_scheduler_enabled
        else None
    )
    try:
        yield
    finally:
        if scheduler_task is not None:
            scheduler_task.cancel()
            try:
                await scheduler_task
            except asyncio.CancelledError:
                pass

app = FastAPI(
    title="WealthIQ AI API",
    description="API for WealthIQ AI personal finance management.",
    version="0.2.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type"],
)

app.include_router(health_router)
app.include_router(auth_router)
app.include_router(finance_router)
app.include_router(categorization_router)
app.include_router(forecasting_router)
app.include_router(planning_router)
app.include_router(insights_router)
app.include_router(providers_router)
app.include_router(twin_router)
app.include_router(alerts_router)
