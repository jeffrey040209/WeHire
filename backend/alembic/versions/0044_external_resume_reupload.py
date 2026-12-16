"""Allow the same external resume to be uploaded after its application is archived."""

from alembic import op
import sqlalchemy as sa

revision = "0044_external_resume_reupload"
down_revision = "0043_market_salary_research"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint("uq_external_resume_content", "external_resume_receipts", type_="unique")
    op.create_index("ix_external_resume_content", "external_resume_receipts", ["vacancy_id", "content_hash"])


def downgrade():
    duplicate = op.get_bind().execute(sa.text(
        "SELECT 1 FROM external_resume_receipts GROUP BY vacancy_id, content_hash "
        "HAVING count(*) > 1 LIMIT 1"
    )).first()
    if duplicate:
        raise RuntimeError("Cannot downgrade while repeat external uploads exist.")
    op.drop_index("ix_external_resume_content", table_name="external_resume_receipts")
    op.create_unique_constraint("uq_external_resume_content", "external_resume_receipts", ["vacancy_id", "content_hash"])
