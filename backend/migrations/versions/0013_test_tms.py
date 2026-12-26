"""The demo's own test TMS, for the hours in which the sandbox takes no writes.

test_tms    the test shipments of one demo account, as relay/simulators/faketms/stored.py keeps them
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "test_tms",
        sa.Column("account", sa.String(40), primary_key=True),
        sa.Column("state", JSONB, nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.drop_table("test_tms")
