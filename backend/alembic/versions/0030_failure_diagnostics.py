"""Value-free failure diagnostics: per LLM call (llm_calls.error_detail) and per failed job attempt
(audit_events.diagnostic). Both hold code locations, exception class names and allowlisted reason
codes only, never exception text, prompts, model output or request data."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0030_failure_diagnostics"
down_revision = "0029_quality_validation"
branch_labels = None
depends_on = None

# (table, new column, guard trigger, guard function, datetime columns in final order, required datetimes)
TABLES = (
    ("llm_calls", "error_detail", "guard_llm_call", "wehire_guard_llm_call", "BEFORE INSERT OR UPDATE OR DELETE",
     ("started_at", "response_received_at", "completed_at", "created_at", "updated_at", "deleted_at"),
     ("started_at", "created_at", "updated_at")),
    ("audit_events", "diagnostic", "guard_append_only", "wehire_guard_append_only", "BEFORE UPDATE OR DELETE",
     ("created_at", "updated_at", "deleted_at"), ("created_at", "updated_at")),
)


def upgrade():
    # Append the new column, then move the datetimes back to the end (the datetime-last convention,
    # as in 0022). Values and defaults are copied exactly; ids and rows are untouched. Each table's
    # append-only guard is suspended only for this copy and restored before commit.
    for table, column, trigger, function, timing, datetimes, required in TABLES:
        op.execute(f"DROP TRIGGER {trigger} ON {table}")
        op.add_column(table, sa.Column(column, postgresql.JSONB(), nullable=True))
        for name in datetimes:
            op.add_column(table, sa.Column("_order_" + name, sa.DateTime(timezone=True)))
        op.execute(f"UPDATE {table} SET " + ", ".join(f"_order_{name}={name}" for name in datetimes))
        op.drop_index(f"ix_{table}_deleted_at", table_name=table)
        for name in datetimes:
            op.drop_column(table, name)
            op.alter_column(table, "_order_" + name, new_column_name=name,
                existing_type=sa.DateTime(timezone=True), nullable=name not in required,
                **({"server_default": sa.func.now()} if name in required else {}))
        op.create_index(f"ix_{table}_deleted_at", table, ["deleted_at"])
        op.execute(f"CREATE TRIGGER {trigger} {timing} ON {table} FOR EACH ROW EXECUTE FUNCTION {function}()")


def downgrade():
    for table, column, trigger, function, timing, *_ in TABLES:
        op.execute(f"DROP TRIGGER {trigger} ON {table}")
        op.drop_column(table, column)
        op.execute(f"CREATE TRIGGER {trigger} {timing} ON {table} FOR EACH ROW EXECUTE FUNCTION {function}()")
