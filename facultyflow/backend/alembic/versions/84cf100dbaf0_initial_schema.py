"""initial_schema

Revision ID: 84cf100dbaf0
Revises: 
Create Date: 2026-11-15 14:54:37.696734

"""
from collections.abc import Sequence

# revision identifiers, used by Alembic.
revision: str = "84cf100dbaf0"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""


def downgrade() -> None:
    """Downgrade schema."""
