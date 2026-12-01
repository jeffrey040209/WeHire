"""Pinned application requirements and append-only candidate answer/evaluation history."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision="0013_candidate_eligibility"
down_revision="0012_question_conditions"
branch_labels=None
depends_on=None


def upgrade():
    def pk():return sa.Column("id",sa.Integer(),sa.Identity(start=1),primary_key=True)
    def integer(name,nullable=False):return sa.Column(name,sa.Integer(),nullable=nullable)
    def stamps():return [sa.Column("created_at",sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False),
        sa.Column("updated_at",sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False),sa.Column("deleted_at",sa.DateTime(timezone=True))]
    op.create_unique_constraint("uq_application_vacancy_scope","applications",["id","vacancy_id"])
    op.create_unique_constraint("uq_configuration_vacancy_scope","vacancy_configurations",["id","vacancy_id"])
    op.create_unique_constraint("uq_questionnaire_item_answer_scope","questionnaire_items",["id","questionnaire_id","configuration_id"])
    op.create_table("application_screening_contexts",pk(),integer("application_id"),integer("vacancy_id"),integer("configuration_id"),integer("bound_by"),sa.Column("basis",sa.String(32),nullable=False),*stamps(),
        sa.ForeignKeyConstraint(["bound_by"],["users.id"],ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["application_id","vacancy_id"],["applications.id","applications.vacancy_id"],ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["configuration_id","vacancy_id"],["vacancy_configurations.id","vacancy_configurations.vacancy_id"],ondelete="RESTRICT"),
        sa.UniqueConstraint("application_id",name="uq_application_screening_context"),
        sa.UniqueConstraint("application_id","configuration_id",name="uq_application_context_scope"),
        sa.CheckConstraint("basis IN ('self_application','first_resume','candidate_confirmation','legacy_resume')",name="application_context_basis"))
    op.create_index("ix_application_screening_contexts_deleted_at","application_screening_contexts",["deleted_at"])
    # Retain the original submission's approved requirements, including retained application
    # history. No-resume applications remain unbound until the candidate explicitly confirms.
    op.execute("""INSERT INTO application_screening_contexts(application_id,vacancy_id,configuration_id,bound_by,basis,created_at,updated_at)
        SELECT first.application_id,a.vacancy_id,first.configuration_id,a.candidate_user_id,'legacy_resume',first.created_at,first.created_at
        FROM (SELECT DISTINCT ON (application_id) application_id,configuration_id,created_at FROM documents ORDER BY application_id,version,id) first
        JOIN applications a ON a.id=first.application_id JOIN vacancy_configurations c ON c.id=first.configuration_id
        WHERE c.vacancy_id=a.vacancy_id AND c.status='approved'""")
    op.create_table("eligibility_submissions",pk(),integer("application_id"),integer("configuration_id"),integer("questionnaire_id"),integer("previous_submission_id",True),integer("sequence"),integer("submitted_by"),
        sa.Column("idempotency_key",sa.String(128),nullable=False),sa.Column("request_data",postgresql.JSONB(),nullable=False),sa.Column("evaluation",postgresql.JSONB(),nullable=False),*stamps(),
        sa.ForeignKeyConstraint(["application_id","configuration_id"],["application_screening_contexts.application_id","application_screening_contexts.configuration_id"],ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["questionnaire_id","configuration_id"],["questionnaires.id","questionnaires.configuration_id"],ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["submitted_by"],["users.id"],ondelete="RESTRICT"),sa.ForeignKeyConstraint(["previous_submission_id"],["eligibility_submissions.id"],ondelete="RESTRICT"),
        sa.UniqueConstraint("application_id","sequence",name="uq_eligibility_sequence"),sa.UniqueConstraint("application_id","idempotency_key",name="uq_eligibility_request"),
        sa.UniqueConstraint("id","questionnaire_id","configuration_id",name="uq_eligibility_submission_scope"),sa.CheckConstraint("sequence>0",name="eligibility_sequence"))
    op.create_index("ix_eligibility_submissions_application_id","eligibility_submissions",["application_id"])
    op.create_index("ix_eligibility_submissions_deleted_at","eligibility_submissions",["deleted_at"])
    op.create_table("candidate_mandatory_answers",pk(),integer("submission_id"),integer("questionnaire_id"),integer("configuration_id"),integer("question_id"),sa.Column("answer",sa.String(24),nullable=False),*stamps(),
        sa.ForeignKeyConstraint(["submission_id","questionnaire_id","configuration_id"],["eligibility_submissions.id","eligibility_submissions.questionnaire_id","eligibility_submissions.configuration_id"],ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["question_id","questionnaire_id","configuration_id"],["questionnaire_items.id","questionnaire_items.questionnaire_id","questionnaire_items.configuration_id"],ondelete="RESTRICT"),
        sa.UniqueConstraint("submission_id","question_id",name="uq_candidate_mandatory_answer"),sa.CheckConstraint("answer IN ('yes','no','need_to_discuss')",name="candidate_mandatory_answer_enum"))
    for name in ("submission_id","deleted_at"):op.create_index("ix_candidate_mandatory_answers_"+name,"candidate_mandatory_answers",[name])
    for table in ("application_screening_contexts","eligibility_submissions","candidate_mandatory_answers"):
        op.execute(f"CREATE TRIGGER guard_{table}_history BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION wehire_guard_append_only()")
    op.execute("""CREATE FUNCTION wehire_guard_context_insert() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE candidate integer;
    BEGIN
      SELECT candidate_user_id INTO candidate FROM applications WHERE id=NEW.application_id FOR UPDATE;
      IF candidate IS DISTINCT FROM NEW.bound_by OR NOT EXISTS
          (SELECT 1 FROM vacancy_configurations WHERE id=NEW.configuration_id AND status='approved' AND deleted_at IS NULL) THEN
        RAISE EXCEPTION 'Invalid application requirement binding' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$""")
    op.execute("CREATE TRIGGER guard_context_insert BEFORE INSERT ON application_screening_contexts FOR EACH ROW EXECUTE FUNCTION wehire_guard_context_insert()")
    op.execute("""CREATE FUNCTION wehire_guard_eligibility_insert() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE candidate integer; previous_id integer; previous_sequence integer;
    BEGIN
      SELECT candidate_user_id INTO candidate FROM applications WHERE id=NEW.application_id AND deleted_at IS NULL FOR UPDATE;
      SELECT id,sequence INTO previous_id,previous_sequence FROM eligibility_submissions WHERE application_id=NEW.application_id ORDER BY sequence DESC LIMIT 1;
      IF candidate IS DISTINCT FROM NEW.submitted_by OR NEW.previous_submission_id IS DISTINCT FROM previous_id
          OR NEW.sequence<>COALESCE(previous_sequence,0)+1 OR NOT EXISTS
          (SELECT 1 FROM questionnaires WHERE id=NEW.questionnaire_id AND configuration_id=NEW.configuration_id AND status='published' AND deleted_at IS NULL)
          OR NOT EXISTS (SELECT 1 FROM applications a JOIN vacancy_lifecycles v ON v.vacancy_id=a.vacancy_id
              WHERE a.id=NEW.application_id AND v.status='approved' AND v.deleted_at IS NULL) THEN
        RAISE EXCEPTION 'Invalid candidate answer submission' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$""")
    op.execute("CREATE TRIGGER guard_eligibility_insert BEFORE INSERT ON eligibility_submissions FOR EACH ROW EXECUTE FUNCTION wehire_guard_eligibility_insert()")
    op.execute("""CREATE FUNCTION wehire_guard_answer_insert() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF NOT EXISTS (SELECT 1 FROM questionnaire_items WHERE id=NEW.question_id AND kind='question')
          OR NOT EXISTS (SELECT 1 FROM eligibility_submissions WHERE id=NEW.submission_id
              AND request_data->'answers' @> jsonb_build_array(jsonb_build_object('question_id',NEW.question_id,'answer',NEW.answer))) THEN
        RAISE EXCEPTION 'Answers must match the original submission and a published question' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$""")
    op.execute("CREATE TRIGGER guard_answer_insert BEFORE INSERT ON candidate_mandatory_answers FOR EACH ROW EXECUTE FUNCTION wehire_guard_answer_insert()")
    op.execute("""CREATE FUNCTION wehire_check_answer_snapshot() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF (SELECT count(*) FROM candidate_mandatory_answers WHERE submission_id=NEW.id)<>
          jsonb_array_length(NEW.request_data->'answers') THEN
        RAISE EXCEPTION 'Answer snapshot is incomplete' USING ERRCODE='23514'; END IF;
      RETURN NULL;
    END $$""")
    op.execute("CREATE CONSTRAINT TRIGGER check_answer_snapshot AFTER INSERT ON eligibility_submissions DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION wehire_check_answer_snapshot()")


def downgrade():
    raise RuntimeError("Preserve application bindings and candidate answer history; use a reviewed forward migration")
