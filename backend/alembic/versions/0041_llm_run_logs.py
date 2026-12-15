"""Developer debugging log: the request and raw response of every LLM call, one row per llm_calls row."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0041_llm_run_logs"
down_revision = "0040_external_vacancies"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("llm_run_logs",
        sa.Column("id", sa.Integer(), sa.Identity(start=1), primary_key=True),
        sa.Column("llm_call_id", sa.Integer(), sa.ForeignKey("llm_calls.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("http_status", sa.Integer()),
        sa.Column("error", sa.String(40)),
        sa.Column("request_payload", postgresql.JSONB(), nullable=False),
        sa.Column("response_payload", postgresql.JSONB()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("llm_call_id"))
    op.create_index("ix_llm_run_logs_deleted_at", "llm_run_logs", ["deleted_at"])


def downgrade():
    # Debugging copies only; the accounting rows in llm_calls are untouched.
    op.drop_table("llm_run_logs")
