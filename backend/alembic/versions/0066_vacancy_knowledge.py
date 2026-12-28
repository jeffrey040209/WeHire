"""Vacancy Knowledge base: project files (from the document library) and links shared with a vacancy's staff."""
from alembic import op
import sqlalchemy as sa

revision = "0066_vacancy_knowledge"
down_revision = "0065_interview_feedback"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "vacancy_knowledge_documents",
        sa.Column("id", sa.Integer(), sa.Identity(start=1), primary_key=True),
        sa.Column("vacancy_id", sa.Integer(), sa.ForeignKey("vacancies.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("document_id", sa.Integer(), sa.ForeignKey("library_documents.id", ondelete="RESTRICT")),
        sa.Column("url", sa.String(2000)),
        sa.Column("title", sa.String(200)),
        sa.Column("topic", sa.String(24), nullable=False, server_default="other"),
        sa.Column("added_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("removed_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("(document_id IS NULL) <> (url IS NULL)", name="ck_vacancy_knowledge_documents_file_or_link"),
        sa.CheckConstraint("topic IN ('project_overview','tech_stack','ways_of_working','roadmap','process','other')",
                           name="ck_vacancy_knowledge_documents_topic"),
    )
    op.create_index("ix_vacancy_knowledge_documents_vacancy_id", "vacancy_knowledge_documents", ["vacancy_id"])
    op.create_index("ix_vacancy_knowledge_documents_deleted_at", "vacancy_knowledge_documents", ["deleted_at"])
    op.create_index("uq_vacancy_knowledge_active", "vacancy_knowledge_documents", ["vacancy_id", "document_id"], unique=True,
                    postgresql_where=sa.text("deleted_at IS NULL AND document_id IS NOT NULL"))


def downgrade():
    op.drop_index("uq_vacancy_knowledge_active", table_name="vacancy_knowledge_documents")
    op.drop_index("ix_vacancy_knowledge_documents_deleted_at", table_name="vacancy_knowledge_documents")
    op.drop_index("ix_vacancy_knowledge_documents_vacancy_id", table_name="vacancy_knowledge_documents")
    op.drop_table("vacancy_knowledge_documents")
