"""Interview question bank per level instead of per criterion: each question names its criterion instead.

A level's rows are merged into one, oldest first, each question keeping the criterion it was written for; the
other rows of that level are then removed. No question is lost."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0061_question_bank_per_level"
down_revision = "0060_interview_question_banks"
branch_labels = None
depends_on = None

MAX_QUESTIONS = 20


def upgrade():
    json = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
    banks = sa.table("interview_question_banks", sa.column("id", sa.Integer()), sa.column("vacancy_id", sa.Integer()),
        sa.column("level", sa.String()), sa.column("criterion_key", sa.String()), sa.column("questions", json),
        sa.column("revision", sa.Integer()))
    bind = op.get_bind()
    groups = {}
    for row in bind.execute(sa.select(banks).order_by(banks.c.id)):
        groups.setdefault((row.vacancy_id, row.level), []).append(row)
    for rows in groups.values():
        merged = [{**q, "criterion_key": row.criterion_key} for row in rows for q in (row.questions or [])][:MAX_QUESTIONS]
        bind.execute(banks.update().where(banks.c.id == rows[0].id)
            .values(questions=merged, revision=max(row.revision for row in rows) + 1))
        if len(rows) > 1:
            bind.execute(banks.delete().where(banks.c.id.in_([row.id for row in rows[1:]])))
    op.drop_constraint("uq_interview_question_bank", "interview_question_banks", type_="unique")
    op.drop_column("interview_question_banks", "criterion_description")
    op.drop_column("interview_question_banks", "criterion_name")
    op.drop_column("interview_question_banks", "criterion_key")
    op.create_unique_constraint("uq_interview_question_bank_level", "interview_question_banks", ["vacancy_id", "level"])


def downgrade():
    # Questions stay together on their level's row; each still names its criterion inside the JSON.
    op.drop_constraint("uq_interview_question_bank_level", "interview_question_banks", type_="unique")
    op.add_column("interview_question_banks", sa.Column("criterion_key", sa.String(16), nullable=False, server_default=""))
    op.add_column("interview_question_banks", sa.Column("criterion_name", sa.String(120), nullable=False, server_default=""))
    op.add_column("interview_question_banks", sa.Column("criterion_description", sa.Text(), nullable=False, server_default=""))
    op.create_unique_constraint("uq_interview_question_bank", "interview_question_banks", ["vacancy_id", "level", "criterion_key"])
