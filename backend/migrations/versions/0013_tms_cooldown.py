"""Share TMS backpressure across processes for the duration of Retry-After."""

import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("tenants", sa.Column("tms_retry_at", sa.DateTime(timezone=True), nullable=True))


def downgrade():
    op.drop_column("tenants", "tms_retry_at")
