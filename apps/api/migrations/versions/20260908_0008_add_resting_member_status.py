"""Add a resting member status that keeps account access enabled."""

from alembic import op

revision = "20260908_0008"
down_revision = "20260907_0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TYPE memberstatus ADD VALUE IF NOT EXISTS 'RESTING'")


def downgrade() -> None:
    # PostgreSQL enum values cannot be removed safely while existing rows may use them.
    pass
