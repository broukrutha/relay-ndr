"""Tie asynchronous replies to the write that produced them."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("action_id", sa.Uuid(), nullable=True))
    op.create_foreign_key("fk_messages_action", "messages", "actions", ["action_id"], ["id"])


def downgrade() -> None:
    op.drop_constraint("fk_messages_action", "messages", type_="foreignkey")
    op.drop_column("messages", "action_id")
