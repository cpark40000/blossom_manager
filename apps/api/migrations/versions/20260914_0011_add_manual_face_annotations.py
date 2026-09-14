"""Mark face boxes manually added during labeling."""

import sqlalchemy as sa
from alembic import op

revision = "20260914_0011"
down_revision = "20260914_0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "face_annotations",
        sa.Column("is_manual", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("face_annotations", "is_manual")
