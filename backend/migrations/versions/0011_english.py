"""What a message says in English, for operators who do not read its language.

messages.english  null: not looked at yet. Empty: it stays untranslated, because
                  it may hold an address.
"""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("messages", sa.Column("english", sa.Text(), nullable=True))


def downgrade():
    op.drop_column("messages", "english")
