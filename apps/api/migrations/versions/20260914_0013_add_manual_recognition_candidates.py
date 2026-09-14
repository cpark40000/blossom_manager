"""Mark members manually added during face candidate review."""

import sqlalchemy as sa
from alembic import op

revision = "20260914_0013"
down_revision = "20260914_0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "face_recognition_candidates",
        sa.Column("is_manual", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("face_recognition_candidates", "is_manual")
