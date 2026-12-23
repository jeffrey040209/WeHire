"""Tech stack per interview level instead of one per vacancy.

Each level's question bank gets its own tech_stack, which sets the tools its questions use and the coding
question's language. Existing banks start from their vacancy's shared tech stack (interview_scorecards.tech_stack),
which stays as the starting value for levels that have no bank yet."""
from alembic import op
import sqlalchemy as sa

revision = "0062_question_bank_tech_stack"
down_revision = "0061_question_bank_per_level"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("interview_question_banks", sa.Column("tech_stack", sa.Text(), nullable=False, server_default=""))
    banks = sa.table("interview_question_banks", sa.column("vacancy_id", sa.Integer()), sa.column("tech_stack", sa.Text()))
    cards = sa.table("interview_scorecards", sa.column("vacancy_id", sa.Integer()), sa.column("tech_stack", sa.Text()))
    bind = op.get_bind()
    for row in bind.execute(sa.select(cards.c.vacancy_id, cards.c.tech_stack).where(cards.c.tech_stack != "")):
        bind.execute(banks.update().where(banks.c.vacancy_id == row.vacancy_id).values(tech_stack=row.tech_stack))


def downgrade():
    op.drop_column("interview_question_banks", "tech_stack")
