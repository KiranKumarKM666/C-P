"""Add BITM AI & ML timetable metadata, auth revocation, and policy columns."""
import sqlalchemy as sa

from alembic import op

revision = "5a9d3e2b1c04"
down_revision = "4f8c2a1d9e03"
branch_labels = None
depends_on = None


def _has_col(inspector: sa.Inspector, table_name: str, col_name: str) -> bool:
    return col_name in {c["name"] for c in inspector.get_columns(table_name)}


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "users" in tables:
        if not _has_col(inspector, "users", "is_active"):
            op.add_column("users", sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()))
        if not _has_col(inspector, "users", "token_version"):
            op.add_column("users", sa.Column("token_version", sa.Integer(), nullable=False, server_default="1"))
        if not _has_col(inspector, "users", "password_changed_at"):
            op.add_column("users", sa.Column("password_changed_at", sa.DateTime(), nullable=True))

    if "courses" in tables:
        if not _has_col(inspector, "courses", "faculty_label"):
            op.add_column("courses", sa.Column("faculty_label", sa.String(length=255), nullable=True))
        if not _has_col(inspector, "courses", "category"):
            op.add_column("courses", sa.Column("category", sa.String(length=32), nullable=False, server_default="Theory"))

    if "timetable_slots" in tables:
        if not _has_col(inspector, "timetable_slots", "batch"):
            op.add_column("timetable_slots", sa.Column("batch", sa.String(length=16), nullable=True))
        if not _has_col(inspector, "timetable_slots", "notes"):
            op.add_column("timetable_slots", sa.Column("notes", sa.String(length=255), nullable=True))

    if "policy_settings" in tables:
        if not _has_col(inspector, "policy_settings", "advisory_upto"):
            op.add_column("policy_settings", sa.Column("advisory_upto", sa.Float(), nullable=False, server_default="85.0"))
        if not _has_col(inspector, "policy_settings", "drop_points"):
            op.add_column("policy_settings", sa.Column("drop_points", sa.Float(), nullable=False, server_default="20.0"))


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "policy_settings" in tables:
        with op.batch_alter_table("policy_settings") as batch_op:
            if _has_col(inspector, "policy_settings", "drop_points"):
                batch_op.drop_column("drop_points")
            if _has_col(inspector, "policy_settings", "advisory_upto"):
                batch_op.drop_column("advisory_upto")

    if "timetable_slots" in tables:
        with op.batch_alter_table("timetable_slots") as batch_op:
            if _has_col(inspector, "timetable_slots", "notes"):
                batch_op.drop_column("notes")
            if _has_col(inspector, "timetable_slots", "batch"):
                batch_op.drop_column("batch")

    if "courses" in tables:
        with op.batch_alter_table("courses") as batch_op:
            if _has_col(inspector, "courses", "category"):
                batch_op.drop_column("category")
            if _has_col(inspector, "courses", "faculty_label"):
                batch_op.drop_column("faculty_label")

    if "users" in tables:
        with op.batch_alter_table("users") as batch_op:
            if _has_col(inspector, "users", "password_changed_at"):
                batch_op.drop_column("password_changed_at")
            if _has_col(inspector, "users", "token_version"):
                batch_op.drop_column("token_version")
            if _has_col(inspector, "users", "is_active"):
                batch_op.drop_column("is_active")
