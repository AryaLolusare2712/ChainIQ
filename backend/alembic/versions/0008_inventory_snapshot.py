"""Add retry-safe inventory movements and forecast snapshots."""
from alembic import op
import sqlalchemy as sa

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("inventory_movements", sa.Column("external_key", sa.String(36), nullable=True))
    op.create_unique_constraint("uq_inventory_movement_external_key", "inventory_movements", ["external_key"])
    op.add_column("demand_forecasts", sa.Column("input_snapshot", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("demand_forecasts", "input_snapshot")
    op.drop_constraint("uq_inventory_movement_external_key", "inventory_movements", type_="unique")
    op.drop_column("inventory_movements", "external_key")
