"""Add optional work mode and advertised salary range to vacancy configurations."""
from alembic import op
import sqlalchemy as sa

revision = "0021_vacancy_work_mode_salary"
down_revision = "0020_llm_validation_errors"
branch_labels = None
depends_on = None
DATETIMES = ("approved_at", "created_at", "updated_at", "deleted_at")


def upgrade():
    # Existing configurations, including approved snapshots, get empty/NULL values; nothing is inferred.
    op.add_column("vacancy_configurations", sa.Column("work_mode", sa.String(16), server_default="", nullable=False))
    op.add_column("vacancy_configurations", sa.Column("salary_min", sa.Integer(), nullable=True))
    op.add_column("vacancy_configurations", sa.Column("salary_max", sa.Integer(), nullable=True))
    op.add_column("vacancy_configurations", sa.Column("salary_currency", sa.String(3), server_default="MYR", nullable=False))
    op.add_column("vacancy_configurations", sa.Column("salary_period", sa.String(8), server_default="month", nullable=False))
    op.create_check_constraint("work_mode", "vacancy_configurations",
        "work_mode IN ('', 'on_site', 'hybrid', 'remote')")
    op.create_check_constraint("salary_period", "vacancy_configurations",
        "salary_period IN ('month', 'year')")
    op.create_check_constraint("salary_range", "vacancy_configurations",
        "(salary_min IS NULL OR salary_min >= 0) AND (salary_max IS NULL OR salary_max >= 0) "
        "AND (salary_min IS NULL OR salary_max IS NULL OR salary_min <= salary_max)")
    # PostgreSQL appends columns; keep the project convention of datetimes last. Copy them
    # transactionally (exact values and defaults) instead of rebuilding the table or IDs. The
    # approved-snapshot guard is suspended only for this copy and restored before commit.
    op.execute("DROP TRIGGER guard_approved_configuration ON vacancy_configurations")
    for name in DATETIMES:
        op.add_column("vacancy_configurations", sa.Column("_salary_" + name, sa.DateTime(timezone=True)))
    op.execute("UPDATE vacancy_configurations SET " + ", ".join(f"_salary_{name}={name}" for name in DATETIMES))
    # The approval check references approved_at; it is recreated unchanged below.
    op.drop_constraint("approval_record", "vacancy_configurations", type_="check")
    # Dropping deleted_at would drop both indexes on it; recreate them identically afterwards.
    op.drop_index("uq_vacancy_active_draft", table_name="vacancy_configurations")
    op.drop_index("ix_vacancy_configurations_deleted_at", table_name="vacancy_configurations")
    for name in DATETIMES:
        op.drop_column("vacancy_configurations", name)
        timestamp = name in ("created_at", "updated_at")
        op.alter_column("vacancy_configurations", "_salary_" + name, new_column_name=name,
            existing_type=sa.DateTime(timezone=True), nullable=not timestamp,
            **({"server_default": sa.func.now()} if timestamp else {}))
    op.create_check_constraint("approval_record", "vacancy_configurations",
        "(status = 'draft' AND approved_by IS NULL AND approved_at IS NULL) OR "
        "(status = 'approved' AND approved_by IS NOT NULL AND approved_at IS NOT NULL)")
    op.create_index("ix_vacancy_configurations_deleted_at", "vacancy_configurations", ["deleted_at"])
    op.create_index("uq_vacancy_active_draft", "vacancy_configurations", ["vacancy_id"], unique=True,
        postgresql_where=sa.text("status = 'draft' AND deleted_at IS NULL"))
    op.execute("CREATE TRIGGER guard_approved_configuration BEFORE UPDATE OR DELETE ON vacancy_configurations "
               "FOR EACH ROW EXECUTE FUNCTION wehire_guard_approved_configuration()")


def downgrade():
    for name in ("salary_range", "salary_period", "work_mode"):
        op.drop_constraint(name, "vacancy_configurations", type_="check")
    # Timestamps remain last after these drops; no reorder is needed on the way down.
    for column in ("salary_period", "salary_currency", "salary_max", "salary_min", "work_mode"):
        op.drop_column("vacancy_configurations", column)
