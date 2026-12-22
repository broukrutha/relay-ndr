"""One platform-wide settings row per brand.

Postgres treats NULLs as distinct, so the (tenant_id, brand) unique constraint
does not stop two rows for the same brand with no tenant."""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index(
        "uq_brand_settings_default_brand",
        "brand_settings",
        ["brand"],
        unique=True,
        postgresql_where=sa.text("tenant_id IS NULL"),
    )


def downgrade():
    op.drop_index("uq_brand_settings_default_brand", table_name="brand_settings")
