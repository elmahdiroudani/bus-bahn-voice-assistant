import asyncio

from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import URL, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from tests.integration.conftest import alembic_config


async def _scalar(url: URL, sql: str) -> object:
    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            return (await conn.execute(text(sql))).scalar()
    finally:
        await engine.dispose()


async def test_vector_extension_is_installed(owner_engine: AsyncEngine) -> None:
    async with owner_engine.connect() as conn:
        version = (
            await conn.execute(text("SELECT extversion FROM pg_extension WHERE extname = 'vector'"))
        ).scalar_one_or_none()

    assert version is not None


async def test_database_is_at_head_revision(
    owner_engine: AsyncEngine, migrated_database: URL
) -> None:
    head = ScriptDirectory.from_config(alembic_config(migrated_database)).get_current_head()
    async with owner_engine.connect() as conn:
        current = (await conn.execute(text("SELECT version_num FROM alembic_version"))).scalar_one()

    assert head is not None
    assert current == head


def test_upgrade_downgrade_upgrade_on_fresh_database(scratch_database: URL) -> None:
    config = alembic_config(scratch_database)
    tenants_table = "SELECT to_regclass('public.tenants')"

    command.upgrade(config, "head")
    assert asyncio.run(_scalar(scratch_database, tenants_table)) is not None

    command.downgrade(config, "base")
    assert asyncio.run(_scalar(scratch_database, tenants_table)) is None

    command.upgrade(config, "head")
    assert asyncio.run(_scalar(scratch_database, tenants_table)) is not None
