"""Add a local group-photo labeling dataset."""

import sqlalchemy as sa
from alembic import op

revision = "20260914_0009"
down_revision = "20260908_0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    label_status = sa.Enum("UNLABELED", "LABELED", "UNKNOWN", "IGNORE", name="facelabelstatus")
    label_status.create(op.get_bind(), checkfirst=True)
    op.create_table(
        "face_dataset_photos",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("source_filename", sa.String(length=500), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("detection_completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("detection_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_filename"),
    )
    op.create_table(
        "face_annotations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("dataset_photo_id", sa.String(length=36), nullable=False),
        sa.Column("face_index", sa.Integer(), nullable=False),
        sa.Column("x", sa.Integer(), nullable=False),
        sa.Column("y", sa.Integer(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("member_id", sa.String(length=36), nullable=True),
        sa.Column("label_status", label_status, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["dataset_photo_id"], ["face_dataset_photos.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["member_id"], ["members.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("dataset_photo_id", "face_index", name="uq_face_annotation_photo_index"),
    )


def downgrade() -> None:
    op.drop_table("face_annotations")
    op.drop_table("face_dataset_photos")
    sa.Enum(name="facelabelstatus").drop(op.get_bind(), checkfirst=True)
