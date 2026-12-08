import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import inspect
from sqlalchemy.engine import Connection
from sqlalchemy.exc import SQLAlchemyError

from app.api.routes import router
from app.core.config import settings
from app.core.database import Base, SessionLocal, engine
from app.models import db_models as _db_models
from app.workers.monitor_worker import run_monitoring_cycle


logger = logging.getLogger(__name__)


def _migrate_alert_symbols(connection: Connection) -> None:
    if connection.dialect.name != "mysql":
        return

    inspector = inspect(connection)
    if not inspector.has_table("alerts"):
        return

    checks = inspector.get_check_constraints("alerts")
    if any(check.get("name") == "ck_alert_symbol" for check in checks):
        connection.exec_driver_sql(
            "ALTER TABLE alerts DROP CHECK ck_alert_symbol"
        )

    symbol_column = next(
        column
        for column in inspector.get_columns("alerts")
        if column["name"] == "symbol"
    )
    if getattr(symbol_column["type"], "length", 0) < 32:
        connection.exec_driver_sql(
            "ALTER TABLE alerts MODIFY COLUMN symbol VARCHAR(32) NOT NULL"
        )


async def _monitoring_loop() -> None:
    while True:
        await asyncio.sleep(60)
        try:
            async with SessionLocal() as db:
                await run_monitoring_cycle(db)
        except SQLAlchemyError:
            logger.exception("Scheduled market monitoring cycle failed")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
        await connection.run_sync(_migrate_alert_symbols)
    monitoring_task = asyncio.create_task(
        _monitoring_loop(),
        name="market-monitor",
    )
    try:
        yield
    finally:
        monitoring_task.cancel()
        try:
            await monitoring_task
        except asyncio.CancelledError:
            pass
        await engine.dispose()


app = FastAPI(lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_url, "http://localhost:3000"],
    allow_origin_regex=r"https://.*\.vercel\.app",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router)
