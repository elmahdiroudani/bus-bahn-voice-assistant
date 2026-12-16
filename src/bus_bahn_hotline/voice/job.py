"""Parsing of trusted job metadata set by the token endpoint (see api/voice.py)."""

import json
import uuid
from typing import cast

from sqlalchemy.ext.asyncio import AsyncEngine

from bus_bahn_hotline.tenancy.demo_tenants import DemoTenant, get_demo_tenant_by_id
from bus_bahn_hotline.tenancy.verification import tenant_exists


def tenant_from_metadata(metadata: str) -> DemoTenant | None:
    """Return the demo tenant named by ``{"tenant_id": "<uuid>"}``, or None for anything else.

    Strict on purpose: unexpected keys, wrong types or unknown IDs are rejected, never guessed.
    """
    try:
        parsed: object = json.loads(metadata)
    except json.JSONDecodeError:
        return None
    if not isinstance(parsed, dict):
        return None
    payload = cast(dict[str, object], parsed)
    if set(payload) != {"tenant_id"} or not isinstance(payload["tenant_id"], str):
        return None
    try:
        tenant_id = uuid.UUID(payload["tenant_id"])
    except ValueError:
        return None
    return get_demo_tenant_by_id(tenant_id)


async def resolve_tenant(engine: AsyncEngine, metadata: str) -> DemoTenant | None:
    """The worker's tenant gate: the metadata must name an allowlisted demo tenant AND the
    database (queried as the non-owner role under RLS) must contain it. Database errors propagate.
    """
    tenant = tenant_from_metadata(metadata)
    if tenant is None:
        return None
    return tenant if await tenant_exists(engine, tenant.tenant_id) else None
