"""How far an account's failed deliveries have been read from the TMS.

tenants.feed      the next page, and what was read so far
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("tenants", sa.Column("feed", JSONB, nullable=True))


def downgrade():
    op.drop_column("tenants", "feed")
