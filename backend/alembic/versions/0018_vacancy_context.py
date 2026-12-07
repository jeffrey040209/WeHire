"""vacancy project context selections

Revision ID: 0018_vacancy_context
Revises: 0017_document_rag
"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = '0018_vacancy_context'
down_revision: str | Sequence[str] | None = '0017_document_rag'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # References only: selections point at private library versions and never copy content.
    op.create_table('vacancy_context_documents',
    sa.Column('id', sa.Integer(), sa.Identity(always=False, start=1), nullable=False),
    sa.Column('configuration_id', sa.Integer(), nullable=False),
    sa.Column('document_id', sa.Integer(), nullable=False),
    sa.Column('version_id', sa.Integer(), nullable=False),
    sa.Column('selected_by', sa.Integer(), nullable=False),
    sa.Column('removed_by', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['configuration_id'], ['vacancy_configurations.id'], name=op.f('fk_vacancy_context_documents_configuration_id_vacancy_configurations'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['document_id'], ['library_documents.id'], name=op.f('fk_vacancy_context_documents_document_id_library_documents'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['removed_by'], ['users.id'], name=op.f('fk_vacancy_context_documents_removed_by_users'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['selected_by'], ['users.id'], name=op.f('fk_vacancy_context_documents_selected_by_users'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['version_id'], ['library_versions.id'], name=op.f('fk_vacancy_context_documents_version_id_library_versions'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_vacancy_context_documents'))
    )
    op.create_index(op.f('ix_vacancy_context_documents_configuration_id'), 'vacancy_context_documents', ['configuration_id'], unique=False)
    op.create_index(op.f('ix_vacancy_context_documents_deleted_at'), 'vacancy_context_documents', ['deleted_at'], unique=False)
    op.create_index(op.f('ix_vacancy_context_documents_document_id'), 'vacancy_context_documents', ['document_id'], unique=False)
    op.create_index('uq_vacancy_context_active', 'vacancy_context_documents', ['configuration_id', 'document_id'], unique=True, postgresql_where=sa.text('deleted_at IS NULL'), sqlite_where=sa.text('deleted_at IS NULL'))


def downgrade() -> None:
    op.drop_index('uq_vacancy_context_active', table_name='vacancy_context_documents', postgresql_where=sa.text('deleted_at IS NULL'), sqlite_where=sa.text('deleted_at IS NULL'))
    op.drop_index(op.f('ix_vacancy_context_documents_document_id'), table_name='vacancy_context_documents')
    op.drop_index(op.f('ix_vacancy_context_documents_deleted_at'), table_name='vacancy_context_documents')
    op.drop_index(op.f('ix_vacancy_context_documents_configuration_id'), table_name='vacancy_context_documents')
    op.drop_table('vacancy_context_documents')
