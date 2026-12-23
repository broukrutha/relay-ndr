"""What the customer sees about a parcel: its items, and who brings it.

ndrs.items             sku, name, quantity and picture of each item, as the TMS sends them
ndrs.courier_enc       name and phone number of the delivery person, encrypted
brand_settings.photos  address of the brand's product pictures, with {sku} in it
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("ndrs", sa.Column("items", JSONB, nullable=True))
    op.add_column("ndrs", sa.Column("courier_enc", sa.Text, nullable=True))
    op.add_column("brand_settings", sa.Column("photos", sa.String(300), nullable=True))


def downgrade():
    op.drop_column("brand_settings", "photos")
    op.drop_column("ndrs", "courier_enc")
    op.drop_column("ndrs", "items")
