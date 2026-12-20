"""Store rolling authentication attempts."""
from alembic import op
import sqlalchemy as sa

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("auth_attempts",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("bucket_key", sa.String(64), sa.ForeignKey("auth_throttles.bucket_key", ondelete="CASCADE"), nullable=False),
        sa.Column("occurred_ms", sa.BigInteger(), nullable=False))
    op.create_index("ix_auth_attempts_bucket_key", "auth_attempts", ["bucket_key"])


def downgrade():
    op.drop_table("auth_attempts")
