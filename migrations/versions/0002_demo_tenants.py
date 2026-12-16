"""Seed the three demo tenants with fixed IDs (see bus_bahn_hotline.tenancy.demo_tenants).

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-01

The values are copied, not imported, so this migration stays reproducible if the application
module changes later. A test checks that both lists agree.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DEMO_TENANTS = (
    ("691b0dcb-7a01-4fa5-b465-386e2933927f", "bogestra", "BOGESTRA (Demo)"),
    ("5efc5dc4-ce09-4891-b662-288231eeba05", "dsw21", "DSW21 (Demo)"),
    ("36821aff-cc61-41aa-8c6e-f6f8ac58ab5a", "ruhrbahn", "Ruhrbahn (Demo)"),
)


def upgrade() -> None:
    insert = sa.text(
        "INSERT INTO tenants (id, slug, display_name) VALUES (CAST(:id AS uuid), :slug, :name)"
    )
    for tenant_id, slug, name in DEMO_TENANTS:
        op.execute(insert.bindparams(id=tenant_id, slug=slug, name=name))


def downgrade() -> None:
    delete = sa.text("DELETE FROM tenants WHERE id = CAST(:id AS uuid)")
    for tenant_id, _slug, _name in DEMO_TENANTS:
        op.execute(delete.bindparams(id=tenant_id))
