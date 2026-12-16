"""Demo tenants: trusted configuration, seeded by migration 0002 with the same fixed IDs.

The browser may only *name* one of these slugs; the server maps it to the tenant ID. The LLM and
the caller never select or change the tenant. Display names mark the demo as unofficial.
"""

import uuid
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class DemoTenant:
    slug: str
    tenant_id: uuid.UUID
    display_name: str


DEMO_TENANTS: tuple[DemoTenant, ...] = (
    DemoTenant("bogestra", uuid.UUID("691b0dcb-7a01-4fa5-b465-386e2933927f"), "BOGESTRA (Demo)"),
    DemoTenant("dsw21", uuid.UUID("5efc5dc4-ce09-4891-b662-288231eeba05"), "DSW21 (Demo)"),
    DemoTenant("ruhrbahn", uuid.UUID("36821aff-cc61-41aa-8c6e-f6f8ac58ab5a"), "Ruhrbahn (Demo)"),
)

_BY_SLUG = {tenant.slug: tenant for tenant in DEMO_TENANTS}
_BY_ID = {tenant.tenant_id: tenant for tenant in DEMO_TENANTS}


def get_demo_tenant(slug: str) -> DemoTenant | None:
    return _BY_SLUG.get(slug)


def get_demo_tenant_by_id(tenant_id: uuid.UUID) -> DemoTenant | None:
    return _BY_ID.get(tenant_id)
