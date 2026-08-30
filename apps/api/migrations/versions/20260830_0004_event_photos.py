"""Create event photo metadata."""
from alembic import op
import sqlalchemy as sa
revision = "20260830_0004"
down_revision = "20260830_0003"
branch_labels = None
depends_on = None
def upgrade() -> None:
    op.create_table("event_photos", sa.Column("id", sa.String(36), primary_key=True), sa.Column("event_id", sa.String(36), sa.ForeignKey("events.id"), nullable=False), sa.Column("storage_key", sa.String(500), nullable=False, unique=True), sa.Column("uploaded_by", sa.String(36), sa.ForeignKey("members.id"), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False), sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
def downgrade() -> None:
    op.drop_table("event_photos")
