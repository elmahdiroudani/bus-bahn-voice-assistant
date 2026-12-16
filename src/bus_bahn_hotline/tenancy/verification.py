"""Database check that a tenant exists, performed as the non-owner app role under RLS."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from bus_bahn_hotline.db.models import Tenant
from bus_bahn_hotline.db.tenancy import set_tenant_context


async def tenant_exists(engine: AsyncEngine, tenant_id: uuid.UUID) -> bool:
    async with AsyncSession(engine) as session, session.begin():
        await set_tenant_context(session, tenant_id)
        found = await session.scalar(select(Tenant.id).where(Tenant.id == tenant_id))
    return found is not None
