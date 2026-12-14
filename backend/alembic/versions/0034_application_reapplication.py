"""Allow retained application attempts; services serialize six-calendar-month reapplications."""
from alembic import op
import sqlalchemy as sa

revision = "0034_application_reapplication"
down_revision = "0033_candidate_discovery_runs"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint("uq_applications_candidate_user_id", "applications", type_="unique")
    op.create_index("ix_applications_candidate_vacancy_created", "applications", ["candidate_user_id", "vacancy_id", "created_at"])


def downgrade():
    # Restoring uniqueness with retained attempts would lose history; fail safely.
    bind = op.get_bind()
    if bind.execute(sa.text("SELECT 1 FROM applications GROUP BY candidate_user_id, vacancy_id HAVING count(*) > 1 LIMIT 1")).first():
        raise RuntimeError("Cannot downgrade while repeat applications exist; retain application history.")
    op.drop_index("ix_applications_candidate_vacancy_created", table_name="applications")
    op.create_unique_constraint("uq_applications_candidate_user_id", "applications", ["candidate_user_id", "vacancy_id"])
