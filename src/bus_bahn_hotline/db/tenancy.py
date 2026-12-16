"""Transaction-local tenant context for PostgreSQL row-level security.

RLS is defence in depth: tenant-owned queries must *also* filter by tenant explicitly.
The tenant ID must come from trusted configuration, never from the LLM or caller input.
"""

import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

TENANT_SETTING = "app.tenant_id"


async def set_tenant_context(session: AsyncSession, tenant_id: uuid.UUID) -> None:
    """Bind ``tenant_id`` to the session's current transaction only.

    ``set_config(..., is_local => true)`` reverts at commit/rollback, so the value cannot
    leak to the next user of a pooled connection.
    """
    await session.execute(
        text("SELECT set_config(:setting, :tenant_id, true)"),
        {"setting": TENANT_SETTING, "tenant_id": str(tenant_id)},
    )
