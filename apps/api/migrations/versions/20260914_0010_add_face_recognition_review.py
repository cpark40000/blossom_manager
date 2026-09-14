"""Add versioned face recognition candidates and review state."""

import sqlalchemy as sa
from alembic import op

revision = "20260914_0010"
down_revision = "20260914_0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    model_status = sa.Enum("TRAINING", "READY", "FAILED", name="facemodelstatus")
    recognition_status = sa.Enum("PROCESSING", "READY", "FAILED", name="facerecognitionstatus")
    review_status = sa.Enum("PENDING", "CONFIRMED", "REJECTED", name="facereviewstatus")
    model_status.create(op.get_bind(), checkfirst=True)
    recognition_status.create(op.get_bind(), checkfirst=True)
    review_status.create(op.get_bind(), checkfirst=True)
    op.create_table(
        "face_model_versions",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("algorithm", sa.String(50), nullable=False),
        sa.Column("status", model_status, nullable=False),
        sa.Column("artifact_filename", sa.String(500), nullable=True),
        sa.Column("member_count", sa.Integer(), nullable=False),
        sa.Column("training_face_count", sa.Integer(), nullable=False),
        sa.Column("distance_threshold", sa.Float(), nullable=False),
        sa.Column("metrics_json", sa.Text(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_by", sa.String(36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["members.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("artifact_filename"),
    )
    op.create_table(
        "event_photo_recognitions",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("event_photo_id", sa.String(36), nullable=False),
        sa.Column("model_version_id", sa.String(36), nullable=False),
        sa.Column("status", recognition_status, nullable=False),
        sa.Column("image_width", sa.Integer(), nullable=True),
        sa.Column("image_height", sa.Integer(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["members.id"]),
        sa.ForeignKeyConstraint(["event_photo_id"], ["event_photos.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["model_version_id"], ["face_model_versions.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("event_photo_id", "model_version_id", name="uq_recognition_photo_model"),
    )
    op.create_table(
        "face_recognition_candidates",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("recognition_id", sa.String(36), nullable=False),
        sa.Column("face_index", sa.Integer(), nullable=False),
        sa.Column("x", sa.Integer(), nullable=False),
        sa.Column("y", sa.Integer(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("detection_confidence", sa.Float(), nullable=False),
        sa.Column("predicted_member_id", sa.String(36), nullable=True),
        sa.Column("distance", sa.Float(), nullable=True),
        sa.Column("review_status", review_status, nullable=False),
        sa.Column("reviewed_member_id", sa.String(36), nullable=True),
        sa.Column("reviewed_by", sa.String(36), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["predicted_member_id"], ["members.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["recognition_id"], ["event_photo_recognitions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reviewed_by"], ["members.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["reviewed_member_id"], ["members.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("recognition_id", "face_index", name="uq_recognition_candidate_index"),
    )


def downgrade() -> None:
    op.drop_table("face_recognition_candidates")
    op.drop_table("event_photo_recognitions")
    op.drop_table("face_model_versions")
    sa.Enum(name="facereviewstatus").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="facerecognitionstatus").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="facemodelstatus").drop(op.get_bind(), checkfirst=True)
