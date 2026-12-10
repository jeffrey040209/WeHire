"""Separate candidate professional evidence vectors; no historical backfill or original changes."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from pgvector.sqlalchemy import Vector

revision = "0031_candidate_evidence_index"
down_revision = "0030_failure_diagnostics"
branch_labels = None
depends_on = None


def timestamps():
    return [sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True))]


def upgrade():
    op.create_table("candidate_evidence_indexes",
        sa.Column("id", sa.Integer(), sa.Identity(start=1), primary_key=True),
        sa.Column("extraction_id", sa.Integer(), sa.ForeignKey("evidence_extractions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("job_id", sa.Integer(), sa.ForeignKey("processing_jobs.id", ondelete="RESTRICT"), nullable=False, unique=True),
        sa.Column("profile", postgresql.JSONB(), nullable=False), *timestamps())
    op.create_table("candidate_evidence_chunks",
        sa.Column("id", sa.Integer(), sa.Identity(start=1), primary_key=True),
        sa.Column("index_id", sa.Integer(), sa.ForeignKey("candidate_evidence_indexes.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("fact_id", sa.Integer(), sa.ForeignKey("candidate_evidence.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("source_ids", postgresql.JSONB(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("dimensions", sa.Integer(), nullable=False),
        sa.Column("vector", Vector(), nullable=False), *timestamps(),
        sa.UniqueConstraint("index_id", "ordinal"),
        sa.CheckConstraint("dimensions > 0 AND ordinal > 0", name="candidate_chunk_positive"),
        sa.CheckConstraint("vector_dims(vector) = dimensions", name="candidate_vector_dimensions"))
    for table, columns in (("candidate_evidence_indexes", ("extraction_id", "deleted_at")),
                           ("candidate_evidence_chunks", ("index_id", "deleted_at"))):
        op.execute(f"CREATE TRIGGER guard_append_only BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION wehire_guard_append_only()")
        for column in columns:
            op.create_index(f"ix_{table}_{column}", table, [column])


def downgrade():
    op.drop_table("candidate_evidence_chunks")
    op.drop_table("candidate_evidence_indexes")
