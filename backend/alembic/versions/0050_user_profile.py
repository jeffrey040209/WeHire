"""Candidate contact profile on accounts: first name, last name and contact number.

Nullable: staff and accounts created before this revision have none; candidates are asked to add
them in the portal before applying.
"""
from alembic import op
import sqlalchemy as sa

revision = "0050_user_profile"
down_revision = "0049_hr_vacancy_access"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("first_name", sa.String(80), nullable=True))
    op.add_column("users", sa.Column("last_name", sa.String(80), nullable=True))
    op.add_column("users", sa.Column("phone", sa.String(32), nullable=True))


def downgrade():
    op.drop_column("users", "phone")
    op.drop_column("users", "last_name")
    op.drop_column("users", "first_name")
