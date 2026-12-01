"""Retained screening proposals, pinned inputs and backend-calculated results."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision="0014_resume_matching"
down_revision="0013_candidate_eligibility"
branch_labels=None
depends_on=None

def upgrade():
    op.create_table("screening_results",
        sa.Column("id",sa.Integer(),sa.Identity(start=1),primary_key=True),
        sa.Column("job_id",sa.Integer(),sa.ForeignKey("processing_jobs.id",ondelete="RESTRICT"),nullable=False,unique=True),
        sa.Column("application_id",sa.Integer(),nullable=False),
        sa.Column("configuration_id",sa.Integer(),nullable=False),
        sa.Column("document_id",sa.Integer(),sa.ForeignKey("documents.id",ondelete="RESTRICT"),nullable=False),
        sa.Column("document_version",sa.Integer(),nullable=False),
        sa.Column("extraction_id",sa.Integer(),sa.ForeignKey("evidence_extractions.id",ondelete="RESTRICT"),nullable=False),
        sa.Column("superseded_at_completion",sa.Boolean(),nullable=False),
        sa.Column("calculation",postgresql.JSONB(),nullable=False),
        sa.Column("created_at",sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False),
        sa.Column("updated_at",sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False),
        sa.Column("deleted_at",sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(["application_id","configuration_id"],
            ["application_screening_contexts.application_id","application_screening_contexts.configuration_id"],ondelete="RESTRICT"))
    for field in ("application_id","deleted_at"):
        op.create_index("ix_screening_results_"+field,"screening_results",[field])
    op.execute("CREATE TRIGGER guard_screening_history BEFORE UPDATE OR DELETE ON screening_results FOR EACH ROW EXECUTE FUNCTION wehire_guard_append_only()")
    op.execute("""CREATE FUNCTION wehire_guard_screening_insert() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF NOT EXISTS (SELECT 1 FROM documents d JOIN evidence_extractions e ON e.document_id=d.id
          JOIN processing_jobs j ON j.id=NEW.job_id
          WHERE d.id=NEW.document_id AND d.application_id=NEW.application_id AND d.configuration_id=NEW.configuration_id
            AND d.version=NEW.document_version AND e.id=NEW.extraction_id AND e.document_version=d.version
            AND j.application_id=NEW.application_id AND j.task_type='resume.match'
            AND (j.payload->>'configuration_id')::integer=NEW.configuration_id
            AND (j.payload->>'document_id')::integer=NEW.document_id
            AND (j.payload->>'extraction_id')::integer=NEW.extraction_id) THEN
        RAISE EXCEPTION 'Invalid screening provenance' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$""")
    op.execute("CREATE TRIGGER guard_screening_insert BEFORE INSERT ON screening_results FOR EACH ROW EXECUTE FUNCTION wehire_guard_screening_insert()")

def downgrade():
    raise RuntimeError("Preserve screening history; use a reviewed forward migration")
