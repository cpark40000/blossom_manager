"""Add president to member positions."""

from alembic import op

revision = "20260907_0007"
down_revision = "20260907_0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TYPE position ADD VALUE IF NOT EXISTS 'PRESIDENT'")


def downgrade() -> None:
    # PostgreSQL enum values cannot be removed safely while existing rows may use them.
    pass
