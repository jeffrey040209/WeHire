"""Knowledge base items are files only: links are removed.

Revision ID: 0068_knowledge_files_only
Revises: 0067_drop_knowledge_topic
"""
import sqlalchemy as sa
from alembic import op

revision = "0068_knowledge_files_only"
down_revision = "0067_drop_knowledge_topic"
branch_labels = None
depends_on = None

TABLE = "vacancy_knowledge_documents"


def upgrade():
    op.execute(f"DELETE FROM {TABLE} WHERE document_id IS NULL")
    op.drop_constraint("ck_vacancy_knowledge_documents_file_or_link", TABLE, type_="check")
    op.drop_index("uq_vacancy_knowledge_active", table_name=TABLE)
    op.drop_column(TABLE, "url")
    op.drop_column(TABLE, "title")
    op.alter_column(TABLE, "document_id", existing_type=sa.Integer(), nullable=False)
    op.create_index("uq_vacancy_knowledge_active", TABLE, ["vacancy_id", "document_id"], unique=True,
                    postgresql_where=sa.text("deleted_at IS NULL"))


def downgrade():
    op.drop_index("uq_vacancy_knowledge_active", table_name=TABLE)
    op.alter_column(TABLE, "document_id", existing_type=sa.Integer(), nullable=True)
    op.add_column(TABLE, sa.Column("title", sa.String(200)))
    op.add_column(TABLE, sa.Column("url", sa.String(2000)))
    op.create_check_constraint("ck_vacancy_knowledge_documents_file_or_link", TABLE, "(document_id IS NULL) <> (url IS NULL)")
    op.create_index("uq_vacancy_knowledge_active", TABLE, ["vacancy_id", "document_id"], unique=True,
                    postgresql_where=sa.text("deleted_at IS NULL AND document_id IS NOT NULL"))
