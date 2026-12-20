"""Persist authentication rate limits."""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("auth_throttles",
        sa.Column("bucket_key", sa.String(64), primary_key=True),
        sa.Column("window_id", sa.BigInteger(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False))


def downgrade():
    op.drop_table("auth_throttles")
