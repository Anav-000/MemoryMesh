"""Phase 0 baseline migration.

Revision ID: 0001_phase_0_baseline
Revises:
Create Date: 2026-12-04
"""

from collections.abc import Sequence

# revision identifiers, used by Alembic.
revision: str = "0001_phase_0_baseline"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Establish baseline Alembic tracking before Phase 1 domain tables."""
    pass


def downgrade() -> None:
    """Revert baseline Alembic tracking."""
    pass
