"""Voice calls inside the company's app.

calls             who called, whether it was answered, how long it took and why it ended
messages.spoken   how a message is said aloud, for messages sent during a call
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("messages", sa.Column("spoken", sa.Text, nullable=True))
    op.create_table(
        "calls",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("tenant_id", sa.String(40), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("conversation_id", sa.String(40), sa.ForeignKey("conversations.id"), nullable=False),
        sa.Column("by", sa.String(10), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("reason", sa.String(20), nullable=True),
        sa.Column("voiced", sa.Boolean, nullable=False),
        sa.Column("rang_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("alive_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("said_id", sa.BigInteger, nullable=False),
        sa.Column("turns", sa.Integer, nullable=False),
        sa.Column("silent", sa.Integer, nullable=False),
        sa.Column("closing", sa.Boolean, nullable=False),
    )
    op.create_index(
        "uq_calls_open", "calls", ["conversation_id"], unique=True,
        postgresql_where=sa.text("status IN ('ringing','live')"),
    )
    op.create_index("ix_calls_conversation", "calls", ["conversation_id", "rang_at"])
    op.create_index("ix_calls_voiced", "calls", ["rang_at"], postgresql_where=sa.text("voiced"))


def downgrade():
    op.drop_table("calls")
    op.drop_column("messages", "spoken")
