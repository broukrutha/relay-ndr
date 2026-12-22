"""Live pages, notifications and practice desks on the TMS sandbox.

presence        who has a chat open, how far they have read, who is typing
subscriptions   where a customer or an operator asked to be notified
notices         outbox of notifications: one row per message and subscription
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def moment(name, **kwargs):
    return sa.Column(name, sa.DateTime(timezone=True), **kwargs)


def upgrade():
    op.add_column("ndrs", sa.Column("item", sa.String(160), nullable=True))
    op.add_column("tenants", sa.Column("practice_tag", sa.String(64), nullable=True))
    op.create_index("uq_tenants_practice", "tenants", ["practice_tag"], unique=True)
    op.create_table(
        "presence",
        sa.Column("conversation_id", sa.String(40), sa.ForeignKey("conversations.id"), primary_key=True),
        moment("customer_at"),
        moment("customer_typing_at"),
        sa.Column("customer_seen", sa.BigInteger, nullable=False, server_default="0"),
        moment("desk_at"),
        moment("desk_typing_at"),
        sa.Column("desk_seen", sa.BigInteger, nullable=False, server_default="0"),
        moment("changed_at", nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_presence_changed", "presence", ["changed_at"])
    op.create_table(
        "subscriptions",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("scope", sa.String(60), nullable=False),
        sa.Column("channel", sa.String(10), nullable=False),
        sa.Column("target_enc", sa.Text, nullable=False),
        sa.Column("target_tag", sa.String(64), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("code_tag", sa.String(64), nullable=True),
        moment("code_expires_at", nullable=True),
        sa.Column("code_tries", sa.Integer, nullable=False, server_default="0"),
        moment("created_at", nullable=False),
        moment("updated_at", nullable=False),
        sa.UniqueConstraint("scope", "channel", "target_tag", name="uq_subscriptions_target"),
    )
    op.create_table(
        "notices",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("subscription_id", sa.String(40), sa.ForeignKey("subscriptions.id"), nullable=False),
        sa.Column("conversation_id", sa.String(40), sa.ForeignKey("conversations.id"), nullable=True),
        sa.Column("message_id", sa.BigInteger, sa.ForeignKey("messages.id"), nullable=True),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
        moment("next_attempt_at", nullable=True),
        sa.Column("last_error", sa.String(80), nullable=True),
        moment("created_at", nullable=False),
        moment("settled_at", nullable=True),
    )
    op.create_index(
        "uq_notices_message", "notices", ["subscription_id", "message_id", "kind"], unique=True,
        postgresql_where=sa.text("message_id IS NOT NULL"),
    )
    op.create_index(
        "ix_notices_due", "notices", ["next_attempt_at"], postgresql_where=sa.text("status IN ('waiting','sending')")
    )
    op.create_index("ix_notices_subscription", "notices", ["subscription_id", "created_at"])
    op.create_index("ix_events_tenant", "events", ["tenant_id", "id"])
    op.create_index("ix_events_kind", "events", ["kind", "conversation_id", "created_at"])
    op.create_index("ix_messages_thread", "messages", ["conversation_id", "id"])
    op.create_index("ix_actions_conversation", "actions", ["conversation_id"])
    # Practice shipments used to live in a simulator inside the web process. No
    # TMS knows them, so their unfinished writes are closed instead of sent.
    op.execute(
        "UPDATE actions a SET status = 'cancelled', next_attempt_at = NULL, settled_at = now(),"
        " last_error = 'practice shipment from before the TMS sandbox'"
        " FROM conversations c WHERE c.id = a.conversation_id AND c.channel = 'demo'"
        " AND a.status IN ('pending', 'in_flight', 'uncertain', 'acknowledged')"
    )
    op.execute("UPDATE conversations SET followup_due_at = NULL WHERE channel = 'demo'")


def downgrade():
    for name, table in (
        ("ix_actions_conversation", "actions"),
        ("ix_messages_thread", "messages"),
        ("ix_events_kind", "events"),
        ("ix_events_tenant", "events"),
    ):
        op.drop_index(name, table_name=table)
    for table in ("notices", "subscriptions", "presence"):
        op.drop_table(table)
    op.drop_index("uq_tenants_practice", table_name="tenants")
    op.drop_column("tenants", "practice_tag")
    op.drop_column("ndrs", "item")
