"""Calls that an operator makes themselves.

calls.agent  who is calling, as the customer sees it
calls.line   how the two devices reach each other, encrypted, only while the call is open
"""

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("calls", sa.Column("agent", sa.String(80), nullable=True))
    op.add_column("calls", sa.Column("line", sa.Text(), nullable=True))


def downgrade():
    op.drop_column("calls", "line")
    op.drop_column("calls", "agent")
