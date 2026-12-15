"""Name the agent on each llm_run_logs row so a debugging copy reads without joining llm_calls.

The table is rebuilt rather than altered so agent_name sits with the business columns, ahead of the
timestamps; every existing row is copied with its id and gets its agent from llm_calls.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0042_llm_run_log_agent"
down_revision = "0041_llm_run_logs"
branch_labels = None
depends_on = None

OLD_NAMES = {"pk_llm_run_logs": "constraint", "uq_llm_run_logs_llm_call_id": "constraint",
    "fk_llm_run_logs_llm_call_id_llm_calls": "constraint", "ix_llm_run_logs_deleted_at": "index"}


def upgrade():
    op.rename_table("llm_run_logs", "llm_run_logs_0041")
    for name, kind in OLD_NAMES.items():
        if kind == "index":
            op.execute(f'ALTER INDEX {name} RENAME TO {name}_0041')
        else:
            op.execute(f'ALTER TABLE llm_run_logs_0041 RENAME CONSTRAINT {name} TO {name}_0041')
    op.create_table("llm_run_logs",
        sa.Column("id", sa.Integer(), sa.Identity(start=1), primary_key=True),
        sa.Column("llm_call_id", sa.Integer(), sa.ForeignKey("llm_calls.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("agent_name", sa.String(100), nullable=False),
        sa.Column("http_status", sa.Integer()),
        sa.Column("error", sa.String(40)),
        sa.Column("request_payload", postgresql.JSONB(), nullable=False),
        sa.Column("response_payload", postgresql.JSONB()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("llm_call_id"))
    op.create_index("ix_llm_run_logs_deleted_at", "llm_run_logs", ["deleted_at"])
    op.execute("""INSERT INTO llm_run_logs (id, llm_call_id, agent_name, http_status, error, request_payload,
            response_payload, created_at, updated_at, deleted_at)
        SELECT l.id, l.llm_call_id, c.agent_name, l.http_status, l.error, l.request_payload, l.response_payload,
            l.created_at, l.updated_at, l.deleted_at
        FROM llm_run_logs_0041 l JOIN llm_calls c ON c.id = l.llm_call_id""")
    op.execute("""SELECT setval(pg_get_serial_sequence('llm_run_logs', 'id'),
        COALESCE((SELECT max(id) FROM llm_run_logs), 0) + 1, false)""")
    op.drop_table("llm_run_logs_0041")


def downgrade():
    # Dropping the copied name keeps every payload; agent_name stays available on llm_calls.
    op.drop_column("llm_run_logs", "agent_name")
