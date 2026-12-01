"""Allow several atomic questions per mandatory rule; preserve all earlier publications."""
from alembic import op
import sqlalchemy as sa

revision="0012_question_conditions"
down_revision="0011_mandatory_questionnaires"
branch_labels=None
depends_on=None


def upgrade():
    # Transactional, data-preserving backfill. The prior append-only trigger is restored
    # before migration completion; question text, IDs and publication records do not change.
    op.add_column("questionnaire_items",sa.Column("position",sa.Integer(),server_default="1",nullable=False))
    op.add_column("questionnaire_items",sa.Column("combination",sa.String(8)))
    op.execute("DROP TRIGGER guard_questionnaire_item ON questionnaire_items")
    op.execute("UPDATE questionnaire_items SET position=CASE WHEN kind='question' THEN 1 ELSE 0 END, combination=CASE WHEN kind='question' THEN 'all' ELSE NULL END")
    # PostgreSQL appends columns. Copy the three timestamps transactionally to final
    # positions, retaining exact values/defaults instead of rebuilding the table or IDs.
    op.add_column("questionnaire_items",sa.Column("_condition_created_at",sa.DateTime(timezone=True)))
    op.add_column("questionnaire_items",sa.Column("_condition_updated_at",sa.DateTime(timezone=True)))
    op.add_column("questionnaire_items",sa.Column("_condition_deleted_at",sa.DateTime(timezone=True)))
    op.execute("UPDATE questionnaire_items SET _condition_created_at=created_at, _condition_updated_at=updated_at, _condition_deleted_at=deleted_at")
    op.drop_index("ix_questionnaire_items_deleted_at",table_name="questionnaire_items")
    for name in ("created_at","updated_at","deleted_at"):
        op.drop_column("questionnaire_items",name)
        op.alter_column("questionnaire_items","_condition_"+name,new_column_name=name,
            existing_type=sa.DateTime(timezone=True),nullable=name=="deleted_at",
            **({"server_default":sa.func.now()} if name!="deleted_at" else {}))
    op.create_index("ix_questionnaire_items_deleted_at","questionnaire_items",["deleted_at"])
    op.execute("CREATE TRIGGER guard_questionnaire_item BEFORE UPDATE OR DELETE ON questionnaire_items FOR EACH ROW EXECUTE FUNCTION wehire_guard_append_only()")
    op.drop_constraint("uq_questionnaire_rule","questionnaire_items",type_="unique")
    op.create_unique_constraint("uq_questionnaire_rule_position","questionnaire_items",["questionnaire_id","rule_id","position"])
    op.create_check_constraint("questionnaire_condition_group","questionnaire_items",
        "(kind='question' AND position BETWEEN 1 AND 5 AND combination IN ('all','any') AND combination IS NOT NULL) OR (kind='review_flag' AND position=0 AND combination IS NULL)")
    op.execute("""CREATE OR REPLACE FUNCTION wehire_questionnaire_item_insert() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE parent_status text;
    BEGIN
      -- Serialise inserts for a questionnaire, including concurrent condition/flag inserts.
      SELECT status INTO parent_status FROM questionnaires WHERE id=NEW.questionnaire_id FOR UPDATE;
      IF parent_status IS DISTINCT FROM 'draft' THEN
        RAISE EXCEPTION 'Published questionnaires cannot accept new items' USING ERRCODE='23514'; END IF;
      IF EXISTS (SELECT 1 FROM questionnaire_items WHERE questionnaire_id=NEW.questionnaire_id
          AND rule_id=NEW.rule_id AND (kind<>NEW.kind OR kind='review_flag'
          OR combination IS DISTINCT FROM NEW.combination)) THEN
        RAISE EXCEPTION 'Rule questions must share a policy and cannot coexist with a flag' USING ERRCODE='23514'; END IF;
      IF NEW.kind='question' AND EXISTS (SELECT 1 FROM questionnaire_items
          WHERE questionnaire_id=NEW.questionnaire_id AND rule_id=NEW.rule_id AND kind='question'
          AND lower(regexp_replace(trim(question), '\\s+', ' ', 'g'))=
              lower(regexp_replace(trim(NEW.question), '\\s+', ' ', 'g'))) THEN
        RAISE EXCEPTION 'Duplicate condition question' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$""")


def downgrade():
    raise RuntimeError("Multiple-question and publication history must be retained; use a reviewed forward migration")
