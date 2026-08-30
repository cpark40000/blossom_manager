"""Create monthly attendance award results with co-winner support."""

from alembic import op
import sqlalchemy as sa

revision = "20260830_0003"
down_revision = "20260830_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "attendance_awards",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("award_month", sa.Date(), nullable=False),
        sa.Column("member_id", sa.String(36), sa.ForeignKey("members.id"), nullable=False),
        sa.Column("calculated_score", sa.String(10), nullable=False),
        sa.Column("previous_month_score", sa.String(10)),
        sa.Column("award_type", sa.Enum("SINGLE", "CO_WINNER", name="awardtype"), nullable=False),
        sa.Column("decision_reason", sa.Text()),
        sa.Column("decided_by", sa.String(36), sa.ForeignKey("members.id")),
        sa.Column("policy_snapshot_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("award_month", "member_id", name="uq_award_month_member"),
    )


def downgrade() -> None:
    op.drop_table("attendance_awards")
