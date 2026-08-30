"""Allow members without a nickname at account issuance."""

from alembic import op
import sqlalchemy as sa

revision = "20260830_0005"
down_revision = "20260830_0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("members") as batch_op:
        batch_op.alter_column("nickname", existing_type=sa.String(100), nullable=True)


def downgrade() -> None:
    with op.batch_alter_table("members") as batch_op:
        batch_op.alter_column("nickname", existing_type=sa.String(100), nullable=False)
