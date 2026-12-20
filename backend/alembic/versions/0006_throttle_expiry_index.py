"""Index expired authentication buckets."""
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index("ix_auth_throttles_window_id", "auth_throttles", ["window_id"])


def downgrade():
    op.drop_index("ix_auth_throttles_window_id", table_name="auth_throttles")
