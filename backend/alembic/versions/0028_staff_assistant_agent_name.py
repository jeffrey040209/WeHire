"""Rename the assistant's LLM accounting agent from hr_assistant to staff_assistant.

Existing llm_calls rows are renamed in place. The append-only guard trigger is suspended only for
this single-column rename and restored (same function) before commit; no other accounting field
changes.
"""
from alembic import op

revision = "0028_staff_assistant_agent_name"
down_revision = "0027_hr_assistant"
branch_labels = None
depends_on = None

SCOPE = "(agent_name='{0}' AND configuration_id IS NULL AND source_revision IS NULL) OR (agent_name<>'{0}' AND configuration_id IS NOT NULL AND source_revision IS NOT NULL)"


def _rename(old, new):
    op.execute("DROP TRIGGER guard_llm_call ON llm_calls")
    op.drop_constraint(op.f("ck_llm_calls_llm_configuration_scope"), "llm_calls", type_="check")
    op.execute(f"UPDATE llm_calls SET agent_name='{new}' WHERE agent_name='{old}'")
    op.create_check_constraint(op.f("ck_llm_calls_llm_configuration_scope"), "llm_calls", SCOPE.format(new))
    op.execute("CREATE TRIGGER guard_llm_call BEFORE INSERT OR UPDATE OR DELETE ON llm_calls "
               "FOR EACH ROW EXECUTE FUNCTION wehire_guard_llm_call()")


def upgrade():
    _rename("hr_assistant", "staff_assistant")


def downgrade():
    _rename("staff_assistant", "hr_assistant")
