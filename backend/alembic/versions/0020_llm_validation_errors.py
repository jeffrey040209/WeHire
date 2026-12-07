"""Retain safe structured model-output validation diagnostics."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0020_llm_validation_errors"
down_revision = "0019_ai_drafting"
branch_labels = None
depends_on = None


def upgrade():
    # Existing rows remain NULL; no historical responses can be reconstructed.
    op.add_column("llm_calls", sa.Column("validation_errors", postgresql.JSONB(), nullable=True))


def downgrade():
    op.drop_column("llm_calls", "validation_errors")
