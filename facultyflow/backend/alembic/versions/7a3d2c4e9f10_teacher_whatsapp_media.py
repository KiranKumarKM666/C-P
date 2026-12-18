"""Store original WhatsApp attendance photos (byte-for-byte) linked to their inbound message."""
from alembic import op
import sqlalchemy as sa

from app.services.teacher_whatsapp import TeacherMedia

revision = "7a3d2c4e9f10"
down_revision = "5c1e7a9f3b20"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if "teacher_whatsapp_events" in sa.inspect(bind).get_table_names():
        TeacherMedia.__table__.create(bind, checkfirst=True)


def downgrade():
    TeacherMedia.__table__.drop(op.get_bind(), checkfirst=True)
