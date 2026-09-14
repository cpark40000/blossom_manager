"""Store reviewed event faces as durable learning feedback."""

import sqlalchemy as sa
from alembic import op

revision = "20260914_0014"
down_revision = "20260914_0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "face_learning_feedback",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("member_id", sa.String(length=36), nullable=False),
        sa.Column("source_candidate_id", sa.String(length=36), nullable=True),
        sa.Column("source_event_photo_id", sa.String(length=36), nullable=True),
        sa.Column("source_photo_key", sa.String(length=100), nullable=False),
        sa.Column("embedding_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["member_id"], ["members.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["source_candidate_id"], ["face_recognition_candidates.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["source_event_photo_id"], ["event_photos.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_candidate_id"),
        sa.UniqueConstraint(
            "source_photo_key", "member_id", name="uq_face_learning_feedback_photo_member"
        ),
    )


def downgrade() -> None:
    op.drop_table("face_learning_feedback")
