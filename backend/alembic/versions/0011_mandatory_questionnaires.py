"""Staff-approved mandatory-rule questionnaires; no candidate answers yet."""
from alembic import op
import sqlalchemy as sa

revision="0011_mandatory_questionnaires"
down_revision="0010_remove_ai_versions"
branch_labels=None
depends_on=None

def upgrade():
    def pk():return sa.Column("id",sa.Integer(),sa.Identity(start=1),primary_key=True)
    def fk(name,table,nullable=False):return sa.Column(name,sa.Integer(),sa.ForeignKey(table+".id",ondelete="RESTRICT"),nullable=nullable)
    def stamps():return [sa.Column("created_at",sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False),
        sa.Column("updated_at",sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False),
        sa.Column("deleted_at",sa.DateTime(timezone=True))]
    op.create_unique_constraint("uq_eligibility_rule_scope","eligibility_rules",["id","configuration_id"])
    op.create_table("questionnaires",pk(),fk("job_id","processing_jobs"),fk("configuration_id","vacancy_configurations"),
        sa.Column("source_revision",sa.Integer(),nullable=False),fk("created_by","users"),
        sa.Column("status",sa.String(16),nullable=False,server_default="draft"),
        sa.Column("stale_at_completion",sa.Boolean(),nullable=False),fk("published_by","users",True),
        sa.Column("published_at",sa.DateTime(timezone=True)),*stamps(),
        sa.UniqueConstraint("job_id"),sa.UniqueConstraint("id","configuration_id",name="uq_questionnaire_scope"),
        sa.CheckConstraint("source_revision > 0",name="questionnaire_revision"),
        sa.CheckConstraint("status IN ('draft','published')",name="questionnaire_status"),
        sa.CheckConstraint("(status='draft' AND published_by IS NULL AND published_at IS NULL) OR (status='published' AND published_by IS NOT NULL AND published_at IS NOT NULL)",name="questionnaire_publication"))
    op.create_index("ix_questionnaires_configuration_id","questionnaires",["configuration_id"])
    op.create_index("ix_questionnaires_deleted_at","questionnaires",["deleted_at"])
    op.create_index("uq_questionnaire_published_configuration","questionnaires",["configuration_id"],unique=True,
        postgresql_where=sa.text("status='published' AND deleted_at IS NULL"))
    op.create_table("questionnaire_items",pk(),sa.Column("questionnaire_id",sa.Integer(),nullable=False),
        sa.Column("configuration_id",sa.Integer(),nullable=False),sa.Column("rule_id",sa.Integer(),nullable=False),
        sa.Column("kind",sa.String(16),nullable=False),sa.Column("question",sa.Text()),sa.Column("review_reason",sa.Text()),*stamps(),
        sa.ForeignKeyConstraint(["questionnaire_id","configuration_id"],["questionnaires.id","questionnaires.configuration_id"],ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["rule_id","configuration_id"],["eligibility_rules.id","eligibility_rules.configuration_id"],ondelete="RESTRICT"),
        sa.UniqueConstraint("questionnaire_id","rule_id",name="uq_questionnaire_rule"),
        sa.CheckConstraint("(kind='question' AND question IS NOT NULL AND length(trim(question))>0 AND review_reason IS NULL) OR (kind='review_flag' AND review_reason IS NOT NULL AND length(trim(review_reason))>0 AND question IS NULL)",name="questionnaire_item_kind"))
    op.create_index("ix_questionnaire_items_questionnaire_id","questionnaire_items",["questionnaire_id"])
    op.create_index("ix_questionnaire_items_deleted_at","questionnaire_items",["deleted_at"])
    op.execute("""CREATE FUNCTION wehire_guard_questionnaire() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Questionnaire history is immutable' USING ERRCODE='23514'; END IF;
      IF TG_OP='INSERT' THEN
        IF NEW.status<>'draft' OR NEW.published_by IS NOT NULL OR NEW.published_at IS NOT NULL THEN
          RAISE EXCEPTION 'Questionnaires must start as drafts' USING ERRCODE='23514'; END IF;
        RETURN NEW;
      END IF;
      IF OLD.status<>'draft' OR NEW.status<>'published' OR NEW.stale_at_completion
         OR NEW.published_by IS NULL OR NEW.published_at IS NULL
         OR (to_jsonb(NEW)-'status'-'published_by'-'published_at'-'updated_at') IS DISTINCT FROM
            (to_jsonb(OLD)-'status'-'published_by'-'published_at'-'updated_at') THEN
        RAISE EXCEPTION 'Only explicit draft publication is permitted' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$""")
    op.execute("CREATE TRIGGER guard_questionnaire BEFORE INSERT OR UPDATE OR DELETE ON questionnaires FOR EACH ROW EXECUTE FUNCTION wehire_guard_questionnaire()")
    op.execute("CREATE TRIGGER guard_questionnaire_item BEFORE UPDATE OR DELETE ON questionnaire_items FOR EACH ROW EXECUTE FUNCTION wehire_guard_append_only()")
    op.execute("""CREATE FUNCTION wehire_questionnaire_item_insert() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE parent_status text;
    BEGIN
      SELECT status INTO parent_status FROM questionnaires WHERE id=NEW.questionnaire_id FOR UPDATE;
      IF parent_status IS DISTINCT FROM 'draft' THEN
        RAISE EXCEPTION 'Published questionnaires cannot accept new items' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$""")
    op.execute("CREATE TRIGGER guard_questionnaire_item_insert BEFORE INSERT ON questionnaire_items FOR EACH ROW EXECUTE FUNCTION wehire_questionnaire_item_insert()")

def downgrade():
    raise RuntimeError("Retain questionnaire and publication history; use a reviewed forward migration")
