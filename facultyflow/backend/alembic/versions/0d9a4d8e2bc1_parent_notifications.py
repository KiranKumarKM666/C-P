"""Add parent notification delivery, request and reminder tables."""
import sqlalchemy as sa

from alembic import op
from app.services.parent_notifications import (
    AttendanceAlertState,
    ParentDelivery,
    ParentRequestReceipt,
)

revision = "0d9a4d8e2bc1"
down_revision = "84cf100dbaf0"
branch_labels = None
depends_on = None

TABLES = (ParentDelivery.__table__, ParentRequestReceipt.__table__, AttendanceAlertState.__table__)


def upgrade():
    bind = op.get_bind()
    # The original baseline is empty. A fresh database is bootstrapped by the deployment entrypoint.
    if {"users", "courses", "students", "guardian_links"} <= set(sa.inspect(bind).get_table_names()):
        for table in TABLES:
            table.create(bind, checkfirst=True)


def downgrade():
    for table in reversed(TABLES):
        table.drop(op.get_bind(), checkfirst=True)
