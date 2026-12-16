"""Async database engine creation and connectivity checks."""

import asyncio
import logging

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine
from sqlalchemy.ext.asyncio import create_async_engine as _create_async_engine

from bus_bahn_hotline.config import Settings

logger = logging.getLogger(__name__)


def create_engine(settings: Settings) -> AsyncEngine:
    """Create the application's async engine (non-owner role, lazy connect)."""
    return _create_async_engine(
        settings.database_url.get_secret_value(),
        pool_size=settings.db_pool_size,
        pool_pre_ping=True,
        hide_parameters=True,
    )


async def check_database(engine: AsyncEngine, timeout_seconds: float) -> bool:
    """Return True if ``SELECT 1`` succeeds within ``timeout_seconds``.

    Failures are logged with the exception type only, so connection strings, hosts and
    driver messages never reach logs or HTTP responses.
    """
    try:
        async with asyncio.timeout(timeout_seconds), engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
    except (SQLAlchemyError, OSError, TimeoutError) as exc:
        logger.warning("database readiness check failed", extra={"error_type": type(exc).__name__})
        return False
    return True
