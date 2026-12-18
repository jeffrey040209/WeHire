"""Cached candidate photo per resume version (rules-based extraction)."""
from alembic import op
import sqlalchemy as sa

revision = "0048_document_photos"
down_revision = "0047_staff_notifications"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "document_photos",
        sa.Column("id", sa.Integer(), sa.Identity(start=1), primary_key=True),
        sa.Column("document_id", sa.Integer(), sa.ForeignKey("documents.id", ondelete="RESTRICT"), nullable=False, unique=True),
        sa.Column("image", sa.LargeBinary()),
        sa.Column("extraction_version", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_document_photos_deleted_at", "document_photos", ["deleted_at"])


def downgrade():
    op.drop_table("document_photos")
