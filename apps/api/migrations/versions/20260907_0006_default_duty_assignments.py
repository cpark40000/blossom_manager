"""Add reusable default duty assignments."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20260907_0006"
down_revision = "20260830_0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    duty_type = (
        postgresql.ENUM("VEST", "WATER", name="dutytype", create_type=False)
        if bind.dialect.name == "postgresql"
        else sa.Enum("VEST", "WATER", name="dutytype")
    )
    op.create_table(
        "default_duty_assignments",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("duty_type", duty_type, nullable=False),
        sa.Column("member_id", sa.String(36), sa.ForeignKey("members.id"), nullable=False),
        sa.Column("assigned_by", sa.String(36), sa.ForeignKey("members.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("duty_type", "member_id", name="uq_default_duty_member"),
    )


def downgrade() -> None:
    op.drop_table("default_duty_assignments")
