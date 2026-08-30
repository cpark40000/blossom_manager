"""Create core member, account, venue, and event tables."""

from alembic import op
import sqlalchemy as sa

revision = "20260830_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "members",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("nickname", sa.String(100), nullable=False, unique=True),
        sa.Column("system_role", sa.Enum("ADMIN", "OPERATOR", "MEMBER", name="systemrole"), nullable=False),
        sa.Column("status", sa.Enum("ACTIVE", "INACTIVE", "LEFT", name="memberstatus"), nullable=False),
        sa.Column("joined_at", sa.Date(), nullable=False),
        sa.Column("exclude_from_attendance_rate", sa.Boolean(), nullable=False),
        sa.Column("exclude_from_award", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "venues",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False, unique=True),
        sa.Column("address", sa.String(500)),
        sa.Column("phone", sa.String(50)),
        sa.Column("parking_info", sa.Text()),
        sa.Column("memo", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "accounts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("member_id", sa.String(36), sa.ForeignKey("members.id"), nullable=False, unique=True),
        sa.Column("login_id", sa.String(100), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("must_change_password", sa.Boolean(), nullable=False),
        sa.Column("status", sa.Enum("ACTIVE", "INACTIVE", name="accountstatus"), nullable=False),
        sa.Column("invited_at", sa.DateTime(timezone=True)),
        sa.Column("last_login_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "member_positions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("member_id", sa.String(36), sa.ForeignKey("members.id"), nullable=False),
        sa.Column("position", sa.Enum("DIRECTOR", "COACH", "CAPTAIN", "VICE_CAPTAIN", "TREASURER", name="position"), nullable=False),
        sa.Column("started_at", sa.Date(), nullable=False),
        sa.Column("ended_at", sa.Date()),
        sa.Column("assigned_by", sa.String(36), sa.ForeignKey("members.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("event_type", sa.Enum("TRAINING", "LESSON", "FRIENDLY_MATCH", "TOURNAMENT", "ETC", name="eventtype"), nullable=False),
        sa.Column("start_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("venue_id", sa.String(36), sa.ForeignKey("venues.id")),
        sa.Column("venue_text", sa.String(500)),
        sa.Column("description", sa.Text()),
        sa.Column("is_official_attendance", sa.Boolean(), nullable=False),
        sa.Column("lesson_enabled", sa.Boolean(), nullable=False),
        sa.Column("lesson_weight", sa.String(10), nullable=False),
        sa.Column("status", sa.Enum("SCHEDULED", "CANCELLED", "COMPLETED", name="eventstatus"), nullable=False),
        sa.Column("created_by", sa.String(36), sa.ForeignKey("members.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("title", "start_at", name="uq_events_title_start_at"),
    )


def downgrade() -> None:
    op.drop_table("events")
    op.drop_table("member_positions")
    op.drop_table("accounts")
    op.drop_table("venues")
    op.drop_table("members")
