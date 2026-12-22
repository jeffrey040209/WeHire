"""Track when a vacancy stops accepting new applications or uploads."""
from alembic import op
import sqlalchemy as sa

revision = "0056_vacancy_intake"
down_revision = "0055_interview_source"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("vacancy_lifecycles", sa.Column("intake_closed_at", sa.DateTime(timezone=True), nullable=True))


def downgrade():
    op.drop_column("vacancy_lifecycles", "intake_closed_at")
