"""Store supplier inspection counts."""
from alembic import op
import sqlalchemy as sa

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("supplier_quality",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("supplier_id", sa.Integer(), sa.ForeignKey("suppliers.id"), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("inspected", sa.Integer(), nullable=False),
        sa.Column("defective", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"), nullable=False),
        sa.UniqueConstraint("supplier_id", "day", name="uq_supplier_quality_day"),
        sa.CheckConstraint("inspected > 0 AND defective >= 0 AND defective <= inspected", name="ck_supplier_quality_counts"))
    op.create_index("ix_supplier_quality_supplier_id", "supplier_quality", ["supplier_id"])


def downgrade():
    op.drop_table("supplier_quality")
