"""A level's tech stack becomes its coding language: it now only sets the coding question's language.

The column is renamed and keeps its values, so a level whose tech stack was "PHP" now asks its coding question in
PHP. The questions themselves no longer read a tech stack."""
from alembic import op

revision = "0063_bank_coding_language"
down_revision = "0062_question_bank_tech_stack"
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column("interview_question_banks", "tech_stack", new_column_name="coding_language")


def downgrade():
    op.alter_column("interview_question_banks", "coding_language", new_column_name="tech_stack")
