"""Fixed external vacancy intake mode; existing vacancies remain portal vacancies."""
from alembic import op
import sqlalchemy as sa

revision = "0040_external_vacancies"
down_revision = "0039_builtin_iq"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("vacancy_lifecycles", sa.Column("is_external", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.alter_column("applications", "candidate_user_id", existing_type=sa.Integer(), nullable=True)
    op.add_column("applications", sa.Column("external_name", sa.String(255), nullable=True))
    op.drop_constraint(op.f("ck_application_screening_contexts_application_context_basis"), "application_screening_contexts", type_="check")
    op.create_check_constraint(op.f("ck_application_screening_contexts_application_context_basis"), "application_screening_contexts", "basis IN ('self_application','first_resume','candidate_confirmation','legacy_resume','staff_external')")
    op.execute("""CREATE OR REPLACE FUNCTION wehire_guard_context_insert() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE candidate integer; target integer;
    BEGIN
      SELECT candidate_user_id,vacancy_id INTO candidate,target FROM applications
        WHERE id=NEW.application_id AND deleted_at IS NULL FOR UPDATE;
      IF target IS NULL OR NOT EXISTS (SELECT 1 FROM vacancy_configurations
          WHERE id=NEW.configuration_id AND vacancy_id=target AND status='approved' AND deleted_at IS NULL) THEN
        RAISE EXCEPTION 'Invalid application requirement binding' USING ERRCODE='23514'; END IF;
      IF NEW.basis='staff_external' THEN
        IF candidate IS NOT NULL OR NOT EXISTS (SELECT 1 FROM vacancy_lifecycles
            WHERE vacancy_id=target AND is_external AND status='approved' AND deleted_at IS NULL)
          OR NOT EXISTS (SELECT 1 FROM vacancy_assignments WHERE vacancy_id=target AND user_id=NEW.bound_by AND deleted_at IS NULL)
          OR NOT EXISTS (SELECT 1 FROM users u JOIN user_roles ur ON ur.user_id=u.id JOIN roles r ON r.id=ur.role_id
            WHERE u.id=NEW.bound_by AND u.is_active AND u.deleted_at IS NULL AND ur.deleted_at IS NULL
              AND r.deleted_at IS NULL AND r.name IN ('hr','hiring_manager')) THEN
          RAISE EXCEPTION 'Invalid external application binding' USING ERRCODE='23514'; END IF;
      ELSIF candidate IS NULL OR candidate IS DISTINCT FROM NEW.bound_by THEN
        RAISE EXCEPTION 'Invalid candidate application binding' USING ERRCODE='23514';
      END IF;
      RETURN NEW;
    END $$""")
    op.create_table("external_resume_receipts",
        sa.Column("id", sa.Integer(), sa.Identity(), primary_key=True),
        sa.Column("vacancy_id", sa.Integer(), sa.ForeignKey("vacancies.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("application_id", sa.Integer(), sa.ForeignKey("applications.id", ondelete="RESTRICT"), nullable=False, unique=True),
        sa.Column("uploaded_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("request_key", sa.String(64), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("vacancy_id", "request_key", name="uq_external_resume_request"), sa.UniqueConstraint("vacancy_id", "content_hash", name="uq_external_resume_content"))
    op.create_index("ix_external_resume_receipts_deleted_at", "external_resume_receipts", ["deleted_at"])


def downgrade():
    # Retained external submissions cannot be converted into portal users.
    raise RuntimeError("External intake migration is forward-only; restore a reviewed backup to roll back")


