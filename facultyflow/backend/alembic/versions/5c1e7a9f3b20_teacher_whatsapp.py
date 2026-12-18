"""Add teacher WhatsApp contact, inbound event and confirmation tables."""
from alembic import op
import sqlalchemy as sa

from app.services.teacher_whatsapp import TeacherConfirmation, TeacherContact, TeacherEvent

revision = "5c1e7a9f3b20"
down_revision = "0d9a4d8e2bc1"
branch_labels = None
depends_on = None

TABLES = (TeacherContact.__table__, TeacherEvent.__table__, TeacherConfirmation.__table__)


def upgrade():
    bind = op.get_bind()
    # Same convention as 0d9a4d8e2bc1: a fresh database is bootstrapped by the deployment entrypoint.
    if {"users", "attendance_imports"} <= set(sa.inspect(bind).get_table_names()):
        for table in TABLES:
            table.create(bind, checkfirst=True)


def downgrade():
    for table in reversed(TABLES):
        table.drop(op.get_bind(), checkfirst=True)
