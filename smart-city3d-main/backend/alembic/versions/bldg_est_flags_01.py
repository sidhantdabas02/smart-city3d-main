"""Add building dimension estimation flags."""

from alembic import op

revision = "bldg_est_flags_01"
down_revision = "03bde297c373"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE buildings
        ADD COLUMN IF NOT EXISTS area_is_estimated
        BOOLEAN NOT NULL DEFAULT FALSE
    """)

    op.execute("""
        ALTER TABLE buildings
        ADD COLUMN IF NOT EXISTS floors_are_estimated
        BOOLEAN NOT NULL DEFAULT FALSE
    """)


def downgrade():
    op.drop_column("buildings", "floors_are_estimated")
    op.drop_column("buildings", "area_is_estimated")