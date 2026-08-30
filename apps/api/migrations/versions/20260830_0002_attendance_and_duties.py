"""Create attendance records and separate duty assignment/fulfillment records."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20260830_0002"
down_revision = "20260830_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "attendance_records",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("event_id", sa.String(36), sa.ForeignKey("events.id"), nullable=False),
        sa.Column("member_id", sa.String(36), sa.ForeignKey("members.id"), nullable=False),
        sa.Column("status", sa.Enum("PRESENT", "ABSENT", "LATE", "EXCUSED", "UNKNOWN", name="attendancestatus"), nullable=False),
        sa.Column("source", sa.Enum("MANUAL", "FACE_REVIEW", name="attendancesource"), nullable=False),
        sa.Column("confirmed_by", sa.String(36), sa.ForeignKey("members.id")),
        sa.Column("confirmed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("event_id", "member_id", name="uq_attendance_event_member"),
    )
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        postgresql.ENUM("VEST", "WATER", name="dutytype").create(bind, checkfirst=True)

    for name, actor in (("event_duty_assignments", "assigned_by"), ("event_duty_fulfillments", "recorded_by")):
        duty_type = (
            postgresql.ENUM("VEST", "WATER", name="dutytype", create_type=False)
            if bind.dialect.name == "postgresql"
            else sa.Enum("VEST", "WATER", name="dutytype")
        )
        op.create_table(
            name,
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("event_id", sa.String(36), sa.ForeignKey("events.id"), nullable=False),
            sa.Column("duty_type", duty_type, nullable=False),
            sa.Column("member_id", sa.String(36), sa.ForeignKey("members.id"), nullable=False),
            sa.Column(actor, sa.String(36), sa.ForeignKey("members.id"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.UniqueConstraint("event_id", "duty_type", "member_id", name=f"uq_{'assignment' if 'assignment' in name else 'fulfillment'}_event_duty_member"),
        )


def downgrade() -> None:
    op.drop_table("event_duty_fulfillments")
    op.drop_table("event_duty_assignments")
    op.drop_table("attendance_records")
