import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from bus_bahn_hotline.db.models import Tenant
from bus_bahn_hotline.db.tenancy import set_tenant_context
from bus_bahn_hotline.tenancy.demo_tenants import DEMO_TENANTS, DemoTenant


@pytest.mark.parametrize("demo", DEMO_TENANTS, ids=lambda t: t.slug)
async def test_demo_tenant_is_seeded_and_visible_only_under_own_context(
    app_engine: AsyncEngine, demo: DemoTenant
) -> None:
    async with AsyncSession(app_engine) as session, session.begin():
        await set_tenant_context(session, demo.tenant_id)
        rows = [(r.id, r.slug, r.display_name) for r in await session.scalars(select(Tenant))]

    assert rows == [(demo.tenant_id, demo.slug, demo.display_name)]
