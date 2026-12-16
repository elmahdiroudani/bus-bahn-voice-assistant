import uuid

from sqlalchemy.ext.asyncio import AsyncEngine

from bus_bahn_hotline.tenancy.demo_tenants import DEMO_TENANTS
from bus_bahn_hotline.tenancy.verification import tenant_exists


async def test_seeded_tenant_exists_for_app_role(app_engine: AsyncEngine) -> None:
    assert await tenant_exists(app_engine, DEMO_TENANTS[0].tenant_id) is True


async def test_unknown_tenant_does_not_exist(app_engine: AsyncEngine) -> None:
    assert await tenant_exists(app_engine, uuid.uuid4()) is False
