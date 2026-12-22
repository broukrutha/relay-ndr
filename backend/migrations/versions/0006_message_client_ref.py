"""A customer message resent after a lost reply is stored once.

The private chat sends a random ref with each message and reuses it when the
customer sends the same draft again, so a resend is recognised."""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("messages", sa.Column("client_ref", sa.String(64), nullable=True))
    op.create_index(
        "uq_messages_client_ref",
        "messages",
        ["conversation_id", "client_ref"],
        unique=True,
        postgresql_where=sa.text("client_ref IS NOT NULL"),
    )


def downgrade():
    op.drop_index("uq_messages_client_ref", table_name="messages")
    op.drop_column("messages", "client_ref")
