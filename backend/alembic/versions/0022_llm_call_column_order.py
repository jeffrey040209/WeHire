"""Restore the datetime-last column convention on llm_calls after 0020 appended validation_errors."""
from alembic import op
import sqlalchemy as sa

revision = "0022_llm_call_column_order"
down_revision = "0021_vacancy_work_mode_salary"
branch_labels = None
depends_on = None
DATETIMES = ("started_at", "response_received_at", "completed_at", "created_at", "updated_at", "deleted_at")
REQUIRED = ("started_at", "created_at", "updated_at")


def upgrade():
    # Copy the datetimes transactionally to final positions with exact values/defaults; IDs and
    # accounting rows are untouched. The append-only guard is suspended only for this copy and
    # restored (same function) before commit.
    op.execute("DROP TRIGGER guard_llm_call ON llm_calls")
    for name in DATETIMES:
        op.add_column("llm_calls", sa.Column("_order_" + name, sa.DateTime(timezone=True)))
    op.execute("UPDATE llm_calls SET " + ", ".join(f"_order_{name}={name}" for name in DATETIMES))
    op.drop_index("ix_llm_calls_deleted_at", table_name="llm_calls")
    for name in DATETIMES:
        op.drop_column("llm_calls", name)
        op.alter_column("llm_calls", "_order_" + name, new_column_name=name,
            existing_type=sa.DateTime(timezone=True), nullable=name not in REQUIRED,
            **({"server_default": sa.func.now()} if name in REQUIRED else {}))
    op.create_index("ix_llm_calls_deleted_at", "llm_calls", ["deleted_at"])
    op.execute("CREATE TRIGGER guard_llm_call BEFORE INSERT OR UPDATE OR DELETE ON llm_calls "
               "FOR EACH ROW EXECUTE FUNCTION wehire_guard_llm_call()")


def downgrade():
    # Column order is cosmetic; 0020's downgrade still drops validation_errors by name.
    pass
