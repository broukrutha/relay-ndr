"""Share TMS backpressure across processes for the duration of Retry-After."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade():
    # The first preview used 0013 for the cooldown. Main independently
    # used that number for test_tms. Preserve data on either upgrade path.
    schema = sa.inspect(op.get_bind())
    if not schema.has_table("test_tms"):
        op.create_table(
            "test_tms",
            sa.Column("account", sa.String(40), primary_key=True),
            sa.Column("state", JSONB, nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
    if not any(c["name"] == "tms_retry_at" for c in schema.get_columns("tenants")):
        op.add_column("tenants", sa.Column("tms_retry_at", sa.DateTime(timezone=True), nullable=True))


def downgrade():
    op.drop_column("tenants", "tms_retry_at")
