"""Allow market salary research for a role title that is not one of the staff member's vacancies.

- processing_jobs: salary.market jobs carry no vacancy or application, like assistant.chat.
- llm_calls: salary_research calls may omit the configuration (both columns together) for those jobs;
  vacancy research still records both, and every other agent keeps its existing rule.
- assistant_actions: a market salary card has no vacancy.
Constraints are replaced, not data; no existing row changes.
"""
from alembic import op
import sqlalchemy as sa

revision = "0043_market_salary_research"
down_revision = "0042_llm_run_log_agent"
branch_labels = None
depends_on = None

JOB_SCOPE = ("(task_type IN ('library.index','assistant.chat','salary.market') AND vacancy_id IS NULL AND application_id IS NULL) "
    "OR (task_type NOT IN ('library.index','assistant.chat','salary.market') AND vacancy_id IS NOT NULL)")
LLM_SCOPE = ("(agent_name='staff_assistant' AND configuration_id IS NULL AND source_revision IS NULL) "
    "OR (agent_name='salary_research' AND (configuration_id IS NULL) = (source_revision IS NULL)) "
    "OR (agent_name NOT IN ('staff_assistant','salary_research') AND configuration_id IS NOT NULL AND source_revision IS NOT NULL)")


def _replace_check(table, suffix, condition):
    names = [c["name"] for c in sa.inspect(op.get_bind()).get_check_constraints(table) if c["name"].endswith(suffix)]
    if len(names) != 1:
        raise RuntimeError(f"Expected one existing {suffix} constraint on {table}")
    op.drop_constraint(op.f(names[0]), table, type_="check")
    op.create_check_constraint(op.f(f"ck_{table}_{suffix}"), table, condition)


def upgrade():
    _replace_check("processing_jobs", "job_domain_scope", JOB_SCOPE)
    _replace_check("llm_calls", "llm_configuration_scope", LLM_SCOPE)
    op.alter_column("assistant_actions", "vacancy_id", existing_type=sa.Integer(), nullable=True)


def downgrade():
    raise RuntimeError("Market salary research history may exist; use a reviewed forward migration")
