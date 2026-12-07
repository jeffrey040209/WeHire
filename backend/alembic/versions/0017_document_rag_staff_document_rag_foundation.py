"""staff document RAG foundation

Revision ID: 0017_document_rag
Revises: 0016_screening_review
"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision: str = '0017_document_rag'
down_revision: str | Sequence[str] | None = '0016_screening_review'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Keep prior migrations isolated; expose the shared extension only in this transaction.
    op.execute("SELECT set_config('search_path', current_setting('search_path') || ', public', true)")
    op.execute("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
    op.create_table('library_documents',
    sa.Column('id', sa.Integer(), sa.Identity(always=False, start=1), nullable=False),
    sa.Column('owner_id', sa.Integer(), nullable=False),
    sa.Column('revision', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['owner_id'], ['users.id'], name=op.f('fk_library_documents_owner_id_users'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_library_documents'))
    )
    op.create_index(op.f('ix_library_documents_deleted_at'), 'library_documents', ['deleted_at'], unique=False)
    op.create_index(op.f('ix_library_documents_owner_id'), 'library_documents', ['owner_id'], unique=False)
    op.create_table('library_model_calls',
    sa.Column('id', sa.Integer(), sa.Identity(always=False, start=1), nullable=False),
    sa.Column('actor_id', sa.Integer(), nullable=False),
    sa.Column('job_id', sa.Integer(), nullable=True),
    sa.Column('attempt', sa.Integer(), nullable=True),
    sa.Column('purpose', sa.String(length=16), nullable=False),
    sa.Column('provider', sa.String(length=100), nullable=False),
    sa.Column('model', sa.String(length=200), nullable=False),
    sa.Column('status', sa.String(length=24), nullable=False),
    sa.Column('error_code', sa.String(length=40), nullable=True),
    sa.Column('input_tokens', sa.Integer(), nullable=True),
    sa.Column('total_tokens', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['actor_id'], ['users.id'], name=op.f('fk_library_model_calls_actor_id_users'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['job_id'], ['processing_jobs.id'], name=op.f('fk_library_model_calls_job_id_processing_jobs'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_library_model_calls'))
    )
    op.create_index(op.f('ix_library_model_calls_deleted_at'), 'library_model_calls', ['deleted_at'], unique=False)
    op.create_index(op.f('ix_library_model_calls_job_id'), 'library_model_calls', ['job_id'], unique=False)
    op.create_table('library_versions',
    sa.Column('id', sa.Integer(), sa.Identity(always=False, start=1), nullable=False),
    sa.Column('document_id', sa.Integer(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('original_filename', sa.String(length=255), nullable=False),
    sa.Column('file_type', sa.String(length=8), nullable=False),
    sa.Column('size_bytes', sa.Integer(), nullable=False),
    sa.Column('uploaded_by', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=40), nullable=False),
    sa.Column('latest_job_id', sa.Integer(), nullable=True),
    sa.Column('active_index_job_id', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("file_type IN ('pdf','docx')", name=op.f('ck_library_versions_library_file_type')),
    sa.CheckConstraint('version > 0 AND size_bytes > 0', name=op.f('ck_library_versions_library_positive')),
    sa.ForeignKeyConstraint(['active_index_job_id'], ['processing_jobs.id'], name=op.f('fk_library_versions_active_index_job_id_processing_jobs'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['document_id'], ['library_documents.id'], name=op.f('fk_library_versions_document_id_library_documents'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['latest_job_id'], ['processing_jobs.id'], name=op.f('fk_library_versions_latest_job_id_processing_jobs'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['uploaded_by'], ['users.id'], name=op.f('fk_library_versions_uploaded_by_users'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_library_versions')),
    sa.UniqueConstraint('document_id', 'version', name='uq_library_version')
    )
    op.create_index(op.f('ix_library_versions_deleted_at'), 'library_versions', ['deleted_at'], unique=False)
    op.create_index(op.f('ix_library_versions_document_id'), 'library_versions', ['document_id'], unique=False)
    op.create_table('library_contents',
    sa.Column('id', sa.Integer(), sa.Identity(always=False, start=1), nullable=False),
    sa.Column('version_id', sa.Integer(), nullable=False),
    sa.Column('file_bytes', sa.LargeBinary(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['version_id'], ['library_versions.id'], name=op.f('fk_library_contents_version_id_library_versions'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_library_contents')),
    sa.UniqueConstraint('version_id', name=op.f('uq_library_contents_version_id'))
    )
    op.create_index(op.f('ix_library_contents_deleted_at'), 'library_contents', ['deleted_at'], unique=False)
    op.create_table('library_indexes',
    sa.Column('id', sa.Integer(), sa.Identity(always=False, start=1), nullable=False),
    sa.Column('version_id', sa.Integer(), nullable=False),
    sa.Column('job_id', sa.Integer(), nullable=False),
    sa.Column('profile', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('status', sa.String(length=40), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['job_id'], ['processing_jobs.id'], name=op.f('fk_library_indexes_job_id_processing_jobs'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['version_id'], ['library_versions.id'], name=op.f('fk_library_indexes_version_id_library_versions'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_library_indexes')),
    sa.UniqueConstraint('job_id', name=op.f('uq_library_indexes_job_id'))
    )
    op.create_index(op.f('ix_library_indexes_deleted_at'), 'library_indexes', ['deleted_at'], unique=False)
    op.create_index(op.f('ix_library_indexes_version_id'), 'library_indexes', ['version_id'], unique=False)
    op.create_table('library_receipts',
    sa.Column('id', sa.Integer(), sa.Identity(always=False, start=1), nullable=False),
    sa.Column('owner_id', sa.Integer(), nullable=False),
    sa.Column('request_key', sa.String(length=128), nullable=False),
    sa.Column('version_id', sa.Integer(), nullable=False),
    sa.Column('request_scope', sa.String(length=100), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['owner_id'], ['users.id'], name=op.f('fk_library_receipts_owner_id_users'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['version_id'], ['library_versions.id'], name=op.f('fk_library_receipts_version_id_library_versions'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_library_receipts')),
    sa.UniqueConstraint('owner_id', 'request_key', name='uq_library_upload_request')
    )
    op.create_index(op.f('ix_library_receipts_deleted_at'), 'library_receipts', ['deleted_at'], unique=False)
    op.create_table('library_chunks',
    sa.Column('id', sa.Integer(), sa.Identity(always=False, start=1), nullable=False),
    sa.Column('index_id', sa.Integer(), nullable=False),
    sa.Column('ordinal', sa.Integer(), nullable=False),
    sa.Column('segment_key', sa.String(length=7), nullable=False),
    sa.Column('location', sa.String(length=1000), nullable=False),
    sa.Column('page', sa.Integer(), nullable=True),
    sa.Column('start_char', sa.Integer(), nullable=False),
    sa.Column('end_char', sa.Integer(), nullable=False),
    sa.Column('token_count', sa.Integer(), nullable=False),
    sa.Column('text', sa.Text(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['index_id'], ['library_indexes.id'], name=op.f('fk_library_chunks_index_id_library_indexes'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_library_chunks')),
    sa.UniqueConstraint('index_id', 'ordinal', name='uq_library_chunk')
    )
    op.create_index(op.f('ix_library_chunks_deleted_at'), 'library_chunks', ['deleted_at'], unique=False)
    op.create_index(op.f('ix_library_chunks_index_id'), 'library_chunks', ['index_id'], unique=False)
    op.create_table('library_embeddings',
    sa.Column('id', sa.Integer(), sa.Identity(always=False, start=1), nullable=False),
    sa.Column('chunk_id', sa.Integer(), nullable=False),
    sa.Column('dimensions', sa.Integer(), nullable=False),
    sa.Column('vector', Vector(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint('dimensions > 0', name=op.f('ck_library_embeddings_library_dimensions')),
    sa.ForeignKeyConstraint(['chunk_id'], ['library_chunks.id'], name=op.f('fk_library_embeddings_chunk_id_library_chunks'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_library_embeddings')),
    sa.UniqueConstraint('chunk_id', name=op.f('uq_library_embeddings_chunk_id'))
    )
    op.create_index(op.f('ix_library_embeddings_deleted_at'), 'library_embeddings', ['deleted_at'], unique=False)
    op.alter_column('processing_jobs', 'vacancy_id',
               existing_type=sa.INTEGER(),
               nullable=True)
    op.create_index('uq_library_job_request', 'processing_jobs', ['requested_by_id', 'idempotency_hash'], unique=True, postgresql_where=sa.text('vacancy_id IS NULL'), sqlite_where=sa.text('vacancy_id IS NULL'))
    op.create_check_constraint("ck_processing_jobs_job_domain_scope", "processing_jobs",
        "(task_type = 'library.index' AND vacancy_id IS NULL AND application_id IS NULL) OR (task_type <> 'library.index' AND vacancy_id IS NOT NULL)")
    op.create_check_constraint("ck_library_embeddings_library_vector_dimensions", "library_embeddings", "vector_dims(vector) = dimensions")
    for table in ["library_contents", "library_receipts", "library_indexes", "library_chunks", "library_embeddings"]:
        op.execute(f"CREATE TRIGGER guard_{table}_history BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION wehire_guard_append_only()")
    op.execute("""
        CREATE FUNCTION wehire_guard_library_version() RETURNS trigger AS $$
        BEGIN
            IF ROW(NEW.document_id, NEW.version, NEW.original_filename, NEW.file_type, NEW.size_bytes, NEW.uploaded_by)
               IS DISTINCT FROM ROW(OLD.document_id, OLD.version, OLD.original_filename, OLD.file_type, OLD.size_bytes, OLD.uploaded_by)
            THEN RAISE EXCEPTION 'Original document metadata is immutable' USING ERRCODE='23514'; END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        CREATE TRIGGER guard_library_version_metadata BEFORE UPDATE ON library_versions
        FOR EACH ROW EXECUTE FUNCTION wehire_guard_library_version();
    """)


def downgrade() -> None:
    raise RuntimeError("Preserve document/index history; use a reviewed forward migration")
