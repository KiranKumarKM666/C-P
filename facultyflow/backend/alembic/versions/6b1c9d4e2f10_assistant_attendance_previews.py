"""Add assistant_attendance_previews table for human-in-the-loop assistant attendance commits."""
import sqlalchemy as sa

from alembic import op

revision = "6b1c9d4e2f10"
down_revision = "5a9d3e2b1c04"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "assistant_attendance_previews" not in set(inspector.get_table_names()):
        op.create_table(
            "assistant_attendance_previews",
            sa.Column("preview_id", sa.String(length=64), primary_key=True),
            sa.Column("created_by_id", sa.Integer(), sa.ForeignKey("users.user_id"), nullable=False),
            sa.Column("course_id", sa.Integer(), sa.ForeignKey("courses.course_id"), nullable=False),
            sa.Column("section", sa.String(length=20), nullable=True),
            sa.Column("attendance_date", sa.Date(), nullable=False),
            sa.Column("period", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("payload_json", sa.Text(), nullable=False),
            sa.Column("present_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("absent_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("committed_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_assistant_att_previews_creator", "assistant_attendance_previews", ["created_by_id"])
        op.create_index("ix_assistant_att_previews_course", "assistant_attendance_previews", ["course_id"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "assistant_attendance_previews" in set(inspector.get_table_names()):
        op.drop_index("ix_assistant_att_previews_course", table_name="assistant_attendance_previews")
        op.drop_index("ix_assistant_att_previews_creator", table_name="assistant_attendance_previews")
        op.drop_table("assistant_attendance_previews")
