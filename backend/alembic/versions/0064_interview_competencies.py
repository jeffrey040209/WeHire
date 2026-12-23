"""interview_scorecards becomes interview_competencies: it now holds a vacancy's HR / culture competencies.

tech_stack (replaced by each question bank level's coding_language) and job_id (the AI job of the removed
technical criteria) are dropped; technical stays, as it still names questions written from those criteria.
The constraints, index and id sequence are renamed with the table, so they keep the naming convention.
"""
from alembic import op
import sqlalchemy as sa

revision = "0064_interview_competencies"
down_revision = "0063_bank_coding_language"
branch_labels = None
depends_on = None

OLD, NEW = "interview_scorecards", "interview_competencies"
CONSTRAINTS = [
    (f"pk_{OLD}", f"pk_{NEW}"),
    (f"uq_{OLD}_vacancy_id", f"uq_{NEW}_vacancy_id"),
    (f"fk_{OLD}_vacancy_id_vacancies", f"fk_{NEW}_vacancy_id_vacancies"),
    (f"fk_{OLD}_updated_by_id_users", f"fk_{NEW}_updated_by_id_users"),
    (f"fk_{OLD}_approved_by_id_users", f"fk_{NEW}_approved_by_id_users"),
    (f"ck_{OLD}_interview_scorecard_status", f"ck_{NEW}_interview_competency_status"),
]


def _rename(table, constraints, index, sequence):
    for old, new in constraints:
        op.execute(f"ALTER TABLE {table} RENAME CONSTRAINT {old} TO {new}")
    op.execute(f"ALTER INDEX {index[0]} RENAME TO {index[1]}")
    op.execute(f"ALTER SEQUENCE {sequence[0]} RENAME TO {sequence[1]}")


def upgrade():
    op.drop_column(OLD, "tech_stack")
    op.drop_column(OLD, "job_id")  # drops its foreign key to processing_jobs as well
    op.rename_table(OLD, NEW)
    _rename(NEW, CONSTRAINTS, (f"ix_{OLD}_deleted_at", f"ix_{NEW}_deleted_at"), (f"{OLD}_id_seq", f"{NEW}_id_seq"))


def downgrade():
    # The dropped values are not restored: tech_stack comes back empty and job_id null.
    _rename(NEW, [(new, old) for old, new in CONSTRAINTS], (f"ix_{NEW}_deleted_at", f"ix_{OLD}_deleted_at"),
            (f"{NEW}_id_seq", f"{OLD}_id_seq"))
    op.rename_table(NEW, OLD)
    op.add_column(OLD, sa.Column("tech_stack", sa.Text(), nullable=False, server_default=""))
    op.add_column(OLD, sa.Column("job_id", sa.Integer(), sa.ForeignKey(
        "processing_jobs.id", ondelete="RESTRICT", name=f"fk_{OLD}_job_id_processing_jobs")))
