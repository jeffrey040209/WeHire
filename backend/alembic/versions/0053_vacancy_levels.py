"""One vacancy for several levels (e.g. "Data Analyst ( Junior / Senior )").

Each configuration may list level bands (level, years range, optional pay) that join up with no gaps.
Criteria carry the level whose scorecard they belong to ('' for single-level vacancies), and each
application keeps the level it is scored against: worked out from its experience, or set by staff.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0053_vacancy_levels"
down_revision = "0052_phone_format"
branch_labels = None
depends_on = None

LEVELS = "('', 'intern', 'junior', 'senior', 'lead', 'manager')"


def upgrade():
    op.add_column("vacancy_configurations", sa.Column("levels", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
        nullable=False, server_default=sa.text("'[]'")))
    op.add_column("vacancy_configurations", sa.Column("posted_title", sa.String(200), nullable=False, server_default=""))
    op.add_column("vacancy_configurations", sa.Column("ad_url", sa.String(500), nullable=False, server_default=""))
    op.add_column("screening_criteria", sa.Column("level", sa.String(16), nullable=False, server_default=""))
    op.create_check_constraint("criterion_level", "screening_criteria", f"level IN {LEVELS}")
    op.add_column("applications", sa.Column("level", sa.String(16), nullable=True))
    op.add_column("applications", sa.Column("level_source", sa.String(16), nullable=True))
    op.add_column("applications", sa.Column("experience_years", sa.Numeric(4, 1), nullable=True))
    op.create_check_constraint("application_level", "applications",
        f"(level IS NULL AND level_source IS NULL) OR (level IN {LEVELS} AND level_source IN ('experience', 'staff'))")


def downgrade():
    op.drop_constraint("application_level", "applications", type_="check")
    op.drop_column("applications", "experience_years")
    op.drop_column("applications", "level_source")
    op.drop_column("applications", "level")
    op.drop_constraint("criterion_level", "screening_criteria", type_="check")
    op.drop_column("screening_criteria", "level")
    op.drop_column("vacancy_configurations", "ad_url")
    op.drop_column("vacancy_configurations", "posted_title")
    op.drop_column("vacancy_configurations", "levels")
