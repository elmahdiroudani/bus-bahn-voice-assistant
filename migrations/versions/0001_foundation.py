"""Foundation: pgvector extension and RLS-protected tenant registry.

Revision ID: 0001
Revises:
Create Date: 2026-12-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLE = "bbh_app"  # created outside migrations (see docker/postgres/initdb)


def upgrade() -> None:
    # Vector columns are added later, once the embedding model and dimensions are chosen.
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "tenants",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("slug", sa.Text(), nullable=False),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("slug ~ '^[a-z0-9][a-z0-9-]{1,62}$'", name="ck_tenants_slug_format"),
        sa.PrimaryKeyConstraint("id", name="pk_tenants"),
        sa.UniqueConstraint("slug", name="uq_tenants_slug"),
    )

    # Row-level security: the (non-owner) app role sees only the tenant bound to the current
    # transaction via set_config('app.tenant_id', ..., true). No context -> no rows.
    op.execute("ALTER TABLE tenants ENABLE ROW LEVEL SECURITY")
    op.execute(
        f"""
        CREATE POLICY tenant_isolation ON tenants
            FOR SELECT
            TO {APP_ROLE}
            USING (id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
        """
    )

    # Tenants are trusted configuration: the application may read, never modify.
    op.execute(f"GRANT USAGE ON SCHEMA public TO {APP_ROLE}")
    op.execute(f"GRANT SELECT ON tenants TO {APP_ROLE}")


def downgrade() -> None:
    op.execute(f"REVOKE ALL ON tenants FROM {APP_ROLE}")
    op.drop_table("tenants")  # drops its policy too
    op.execute("DROP EXTENSION IF EXISTS vector")
