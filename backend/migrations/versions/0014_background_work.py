"""Whether the background work runs, and when a shipment was last looked at.

heartbeats        when each kind of background work last finished a pass
ndrs.looked_at    when Relay last asked the TMS what became of a booked re-attempt
"""

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "heartbeats",
        sa.Column("name", sa.String(40), primary_key=True),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
    )
    op.add_column("ndrs", sa.Column("looked_at", sa.DateTime(timezone=True), nullable=True))


def downgrade():
    op.drop_column("ndrs", "looked_at")
    op.drop_table("heartbeats")
