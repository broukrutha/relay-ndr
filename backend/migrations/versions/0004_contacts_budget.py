"""Shared per-key rolling request window and tenant-scoped opt-outs."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("tenants", sa.Column("request_times", JSONB(), nullable=False, server_default="[]"))
    op.add_column("ndrs", sa.Column("contact_tag", sa.String(64)))
    op.create_index("ix_contact", "ndrs", ["tenant_id", "contact_tag"])


def downgrade():
    op.drop_index("ix_contact", table_name="ndrs")
    op.drop_column("ndrs", "contact_tag")
    op.drop_column("tenants", "request_times")
