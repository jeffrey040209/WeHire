"""Add optional minimum CGPA and minimum years of experience to vacancy configurations."""
from alembic import op
import sqlalchemy as sa

revision = "0023_vacancy_cgpa_experience"
down_revision = "0022_llm_call_column_order"
branch_labels = None
depends_on = None
DATETIMES = ("approved_at", "created_at", "updated_at", "deleted_at")


def upgrade():
    # Existing configurations, including approved snapshots, get NULL (no threshold); nothing is inferred.
    op.add_column("vacancy_configurations", sa.Column("min_cgpa", sa.Numeric(3, 2), nullable=True))
    op.add_column("vacancy_configurations", sa.Column("min_experience_years", sa.Integer(), nullable=True))
    op.create_check_constraint("min_cgpa", "vacancy_configurations",
        "min_cgpa IS NULL OR (min_cgpa >= 0 AND min_cgpa <= 4)")
    op.create_check_constraint("min_experience_years", "vacancy_configurations",
        "min_experience_years IS NULL OR (min_experience_years >= 0 AND min_experience_years <= 50)")
    # PostgreSQL appends columns; keep datetimes last as in 0021. The approved-snapshot guard
    # is suspended only for this exact-value copy and restored before commit.
    op.execute("DROP TRIGGER guard_approved_configuration ON vacancy_configurations")
    for name in DATETIMES:
        op.add_column("vacancy_configurations", sa.Column("_cgpa_" + name, sa.DateTime(timezone=True)))
    op.execute("UPDATE vacancy_configurations SET " + ", ".join(f"_cgpa_{name}={name}" for name in DATETIMES))
    op.drop_constraint("approval_record", "vacancy_configurations", type_="check")
    op.drop_index("uq_vacancy_active_draft", table_name="vacancy_configurations")
    op.drop_index("ix_vacancy_configurations_deleted_at", table_name="vacancy_configurations")
    for name in DATETIMES:
        op.drop_column("vacancy_configurations", name)
        timestamp = name in ("created_at", "updated_at")
        op.alter_column("vacancy_configurations", "_cgpa_" + name, new_column_name=name,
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
    # Datetimes remain last after these drops; no reorder is needed on the way down.
    for name in ("min_experience_years", "min_cgpa"):
        op.drop_constraint(name, "vacancy_configurations", type_="check")
        op.drop_column("vacancy_configurations", name)
