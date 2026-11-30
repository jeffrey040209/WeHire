"""Source-supported resume extraction; originals and prior previews are untouched."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision="0009_resume_evidence"
down_revision="0008_resume_documents"
branch_labels=None
depends_on=None

def upgrade():
    def pk():return sa.Column("id",sa.Integer(),sa.Identity(start=1),primary_key=True)
    def fk(name,table,**kw):return sa.Column(name,sa.Integer(),sa.ForeignKey(table+".id",ondelete="RESTRICT"),nullable=False,**kw)
    def stamps():return [sa.Column("created_at",sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False),
        sa.Column("updated_at",sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False),sa.Column("deleted_at",sa.DateTime(timezone=True))]
    op.create_table("evidence_extractions",pk(),fk("job_id","processing_jobs",unique=True),fk("document_id","documents"),
        sa.Column("document_version",sa.Integer(),nullable=False),sa.Column("parser_version",sa.String(32),nullable=False),
        sa.Column("prompt_version",sa.String(32),nullable=False),sa.Column("schema_version",sa.String(32),nullable=False),
        sa.Column("provider",sa.String(32),nullable=False),sa.Column("model",sa.String(100),nullable=False),
        sa.Column("superseded_at_completion",sa.Boolean(),nullable=False),*stamps())
    op.create_index("ix_evidence_extractions_document_id","evidence_extractions",["document_id"])
    op.create_table("evidence_sources",pk(),fk("extraction_id","evidence_extractions"),
        sa.Column("segment_key",sa.String(7),nullable=False),sa.Column("location",sa.String(1000),nullable=False),
        sa.Column("page",sa.Integer()),sa.Column("method",sa.String(32),nullable=False),sa.Column("text",sa.Text(),nullable=False),*stamps(),
        sa.UniqueConstraint("extraction_id","segment_key",name="uq_evidence_source_key"),
        sa.UniqueConstraint("id","extraction_id",name="uq_evidence_source_scope"),
        sa.CheckConstraint("page IS NULL OR page > 0",name="evidence_source_page"))
    op.create_index("ix_evidence_sources_extraction_id","evidence_sources",["extraction_id"])
    op.create_table("candidate_evidence",pk(),fk("extraction_id","evidence_extractions"),
        sa.Column("category",sa.String(32),nullable=False),sa.Column("ordinal",sa.Integer(),nullable=False),
        sa.Column("fields",postgresql.JSONB(),nullable=False),sa.Column("citations",postgresql.JSONB(),nullable=False),*stamps(),
        sa.CheckConstraint("category IN ('skills','employment','projects','education')",name="evidence_category"),
        sa.UniqueConstraint("extraction_id","category","ordinal",name="uq_evidence_ordinal"))
    op.create_index("ix_candidate_evidence_extraction_id","candidate_evidence",["extraction_id"])
    for table in ("evidence_extractions","evidence_sources","candidate_evidence"):
        op.create_index("ix_"+table+"_deleted_at",table,["deleted_at"])
        op.execute(f"CREATE TRIGGER guard_append_only BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION wehire_guard_append_only()")

def downgrade():
    raise RuntimeError("Retain source and evidence history; use a reviewed forward migration")
