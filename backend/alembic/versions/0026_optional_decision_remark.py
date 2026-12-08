"""Replace required decision reason with optional remark, preserving all history."""
from alembic import op
import sqlalchemy as sa

revision = "0026_optional_decision_remark"
down_revision = "0025_assessment_results"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint(op.f("ck_screening_decisions_decision_reason"), "screening_decisions", type_="check")
    op.alter_column("screening_decisions", "reason", new_column_name="remark",
                    existing_type=sa.Text(), existing_nullable=False, nullable=True)


def downgrade():
    raise RuntimeError("Preserve decision history; use a reviewed forward migration")
