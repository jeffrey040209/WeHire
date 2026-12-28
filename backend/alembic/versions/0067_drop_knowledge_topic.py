"""Knowledge base items no longer carry a topic.

Revision ID: 0067_drop_knowledge_topic
Revises: 0066_vacancy_knowledge
"""
import sqlalchemy as sa
from alembic import op

revision = "0067_drop_knowledge_topic"
down_revision = "0066_vacancy_knowledge"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint("ck_vacancy_knowledge_documents_topic", "vacancy_knowledge_documents", type_="check")
    op.drop_column("vacancy_knowledge_documents", "topic")


def downgrade():
    op.add_column("vacancy_knowledge_documents", sa.Column("topic", sa.String(24), nullable=False, server_default="other"))
    op.create_check_constraint("ck_vacancy_knowledge_documents_topic", "vacancy_knowledge_documents",
                               "topic IN ('project_overview','tech_stack','ways_of_working','roadmap','process','other')")
