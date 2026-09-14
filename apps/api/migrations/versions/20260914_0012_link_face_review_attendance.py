"""Link staged face-review attendance to its recognition result."""

import sqlalchemy as sa
from alembic import op

revision = "20260914_0012"
down_revision = "20260914_0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("attendance_records", sa.Column("source_reference_id", sa.String(36), nullable=True))
    op.create_index(
        "ix_attendance_source_reference_id",
        "attendance_records",
        ["source_reference_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_attendance_source_reference_id", table_name="attendance_records")
    op.drop_column("attendance_records", "source_reference_id")
