"""Add student_credential_folders and student_credentials tables."""
import sqlalchemy as sa

from alembic import op
from app.models import StudentCredential, StudentCredentialFolder

revision = "4f8c2a1d9e03"
down_revision = "0d9a4d8e2bc1"
branch_labels = None
depends_on = None

TABLES = (StudentCredentialFolder.__table__, StudentCredential.__table__)


def upgrade() -> None:
    bind = op.get_bind()
    # Match 0d9a4d8e2bc1: baseline migration is empty, so guard FK table creation on core tables.
    if {"users", "students"} <= set(sa.inspect(bind).get_table_names()):
        for table in TABLES:
            table.create(bind, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    for table in reversed(TABLES):
        table.drop(bind, checkfirst=True)
