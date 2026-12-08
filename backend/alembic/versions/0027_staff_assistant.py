"""Private read-only assistant conversations, tool receipts and unbound chat jobs."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0027_hr_assistant"
down_revision = "0026_optional_decision_remark"
branch_labels = None
depends_on = None


def upgrade():
    def pk():
        return sa.Column("id", sa.Integer(), sa.Identity(), primary_key=True)

    def fk(name, table, nullable=False):
        return sa.Column(
            name,
            sa.Integer(),
            sa.ForeignKey(table + ".id", ondelete="RESTRICT"),
            nullable=nullable,
        )

    def stamps():
        return [
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.Column("deleted_at", sa.DateTime(timezone=True)),
        ]

    op.create_table("assistant_conversations", pk(), fk("owner_id", "users"), *stamps())
    op.create_table(
        "assistant_messages",
        pk(),
        fk("conversation_id", "assistant_conversations"),
        fk("job_id", "processing_jobs", True),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("idempotency_key", sa.String(128)),
        sa.Column("references", JSONB(), nullable=False),
        *stamps(),
        sa.UniqueConstraint("job_id"),
        sa.UniqueConstraint(
            "conversation_id", "idempotency_key", name="uq_assistant_message_request"
        ),
        sa.CheckConstraint(
            "role IN ('user','assistant')", name="assistant_message_role"
        )
    )
    op.create_table(
        "assistant_tool_calls",
        pk(),
        fk("job_id", "processing_jobs"),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("tool_name", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        *stamps(),
        sa.UniqueConstraint(
            "job_id", "attempt", "position", name="uq_assistant_tool_execution"
        )
    )
    for table, field in [
        ("assistant_conversations", "owner_id"),
        ("assistant_messages", "conversation_id"),
        ("assistant_tool_calls", "job_id"),
    ]:
        op.create_index("ix_" + table + "_" + field, table, [field])
        op.create_index("ix_" + table + "_deleted_at", table, ["deleted_at"])
    # The historical migration passed a full name through the naming convention.
    checks = sa.inspect(op.get_bind()).get_check_constraints("processing_jobs")
    names = [c["name"] for c in checks if c["name"].endswith("job_domain_scope")]
    if len(names) != 1:
        raise RuntimeError("Expected one existing job domain constraint")
    op.drop_constraint(op.f(names[0]), "processing_jobs", type_="check")
    op.create_check_constraint(
        op.f("ck_processing_jobs_job_domain_scope"),
        "processing_jobs",
        "(task_type IN ('library.index','assistant.chat') AND vacancy_id IS NULL AND application_id IS NULL) OR (task_type NOT IN ('library.index','assistant.chat') AND vacancy_id IS NOT NULL)",
    )
    op.alter_column(
        "llm_calls", "configuration_id", existing_type=sa.Integer(), nullable=True
    )
    op.alter_column(
        "llm_calls", "source_revision", existing_type=sa.Integer(), nullable=True
    )
    op.create_check_constraint(
        op.f("ck_llm_calls_llm_configuration_scope"),
        "llm_calls",
        "(agent_name='hr_assistant' AND configuration_id IS NULL AND source_revision IS NULL) OR (agent_name<>'hr_assistant' AND configuration_id IS NOT NULL AND source_revision IS NOT NULL)",
    )


def downgrade():
    raise RuntimeError(
        "Preserve private conversation and accounting history; use a reviewed forward migration"
    )
