"""The worker's tenant gate: allowlist AND database must agree, otherwise the job is refused."""

import json
import uuid
from collections.abc import AsyncIterator

import pytest
from alembic import command
from sqlalchemy import URL
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from bus_bahn_hotline.tenancy.demo_tenants import DEMO_TENANTS
from bus_bahn_hotline.voice.job import resolve_tenant
from tests.integration.conftest import alembic_config

DEMO = DEMO_TENANTS[1]


def metadata(tenant_id: uuid.UUID | str) -> str:
    return json.dumps({"tenant_id": str(tenant_id)})


async def test_seeded_demo_tenant_is_accepted(app_engine: AsyncEngine) -> None:
    assert await resolve_tenant(app_engine, metadata(DEMO.tenant_id)) == DEMO


@pytest.mark.parametrize("bad", ["", "{}", "not json", metadata(uuid.uuid4())])
async def test_malformed_or_unknown_metadata_is_refused(app_engine: AsyncEngine, bad: str) -> None:
    assert await resolve_tenant(app_engine, bad) is None


@pytest.fixture
def unseeded_database(scratch_database: URL) -> URL:
    """A database migrated only to 0001: the schema exists, the demo tenants are NOT seeded.

    Synchronous on purpose: Alembic's async env runs its own event loop.
    """
    command.upgrade(alembic_config(scratch_database), "0001")
    return scratch_database


@pytest.fixture
async def engine_without_seed(unseeded_database: URL, app_url: URL) -> AsyncIterator[AsyncEngine]:
    """App-role engine on the unseeded database."""
    engine = create_async_engine(app_url.set(database=unseeded_database.database))
    yield engine
    await engine.dispose()


async def test_allowlisted_tenant_missing_from_database_is_refused(
    engine_without_seed: AsyncEngine,
) -> None:
    assert await resolve_tenant(engine_without_seed, metadata(DEMO.tenant_id)) is None
