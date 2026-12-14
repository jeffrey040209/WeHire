"""Staff-confirmed assistant action cards; the model only proposes them."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0037_assistant_actions"
down_revision = "0036_builtin_disc_reports"
branch_labels = None
depends_on = None


def upgrade():
    def fk(name, table, nullable=False):
        return sa.Column(name, sa.Integer(), sa.ForeignKey(table + ".id", ondelete="RESTRICT"), nullable=nullable)

    op.create_table("assistant_actions",
        sa.Column("id", sa.Integer(), sa.Identity(), primary_key=True),
        fk("conversation_id", "assistant_conversations"), fk("message_id", "assistant_messages"),
        fk("owner_id", "users"), sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("tool", sa.String(64), nullable=False), fk("vacancy_id", "vacancies"),
        fk("application_id", "applications", True),
        sa.Column("proposal", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("result", postgresql.JSONB()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("message_id", "position", name="uq_assistant_action_position"),
        sa.CheckConstraint("status IN ('proposed','confirmed','dismissed')",
            name="assistant_action_status"))
    for field in ("conversation_id", "message_id", "owner_id", "vacancy_id", "application_id", "deleted_at"):
        op.create_index(f"ix_assistant_actions_{field}", "assistant_actions", [field])


def downgrade():
    if op.get_bind().execute(sa.text("SELECT 1 FROM assistant_actions LIMIT 1")).first():
        raise RuntimeError("Cannot discard assistant action history during downgrade")
    op.drop_table("assistant_actions")
