"""Versioned resume originals in BYTEA, with atomic upload idempotency receipts."""
from alembic import op
import sqlalchemy as sa

revision="0008_resume_documents"
down_revision="0007_llm_calls"
branch_labels=None
depends_on=None


def upgrade():
    def pk():return sa.Column("id",sa.Integer(),sa.Identity(start=1),primary_key=True)
    def fk(name,table,**kwargs):return sa.Column(name,sa.Integer(),sa.ForeignKey(table+".id",ondelete="RESTRICT"),nullable=False,**kwargs)
    def stamps():return [sa.Column("created_at",sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False),
        sa.Column("updated_at",sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False),sa.Column("deleted_at",sa.DateTime(timezone=True))]
    op.create_table("documents",pk(),fk("application_id","applications"),fk("configuration_id","vacancy_configurations"),
        sa.Column("version",sa.Integer(),nullable=False),sa.Column("original_filename",sa.String(255),nullable=False),
        sa.Column("file_type",sa.String(8),nullable=False),sa.Column("media_type",sa.String(100),nullable=False),
        sa.Column("size_bytes",sa.Integer(),nullable=False),fk("uploaded_by","users"),
        sa.Column("validation_version",sa.String(32),nullable=False),sa.Column("security_status",sa.String(32),nullable=False),
        sa.Column("text_status",sa.String(32),nullable=False),sa.Column("text_truncated",sa.Boolean(),nullable=False),
        sa.Column("extraction_version",sa.String(32),nullable=False),*stamps(),
        sa.UniqueConstraint("application_id","version",name="uq_document_application_version"),
        sa.CheckConstraint("version > 0 AND size_bytes > 0",name="document_positive_values"),
        sa.CheckConstraint("file_type IN ('pdf','docx')",name="document_type"))
    op.create_index("ix_documents_application_id","documents",["application_id"])
    op.create_table("document_contents",pk(),fk("document_id","documents",unique=True),
        sa.Column("file_bytes",sa.LargeBinary(),nullable=False),sa.Column("extracted_text",sa.Text()),*stamps())
    op.create_table("resume_upload_receipts",pk(),fk("application_id","applications"),fk("document_id","documents"),
        fk("uploaded_by","users"),sa.Column("idempotency_key",sa.String(128),nullable=False),sa.Column("submitted_filename",sa.String(255),nullable=False),*stamps(),
        sa.UniqueConstraint("application_id","idempotency_key",name="uq_resume_upload_key"))
    for table in ["documents","document_contents","resume_upload_receipts"]:
        op.create_index("ix_"+table+"_deleted_at",table,["deleted_at"])
    for table in ["document_contents","resume_upload_receipts"]:
        op.execute(f"CREATE TRIGGER guard_append_only BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION wehire_guard_append_only()")


def downgrade():
    raise RuntimeError("Use a reviewed forward migration; retain original resumes and submission history.")
