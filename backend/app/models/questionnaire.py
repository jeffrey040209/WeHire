"""Immutable generated questionnaires and one-time, explicit assigned-staff publication."""
from datetime import datetime
from sqlalchemy import Boolean,CheckConstraint,DateTime,ForeignKey,ForeignKeyConstraint,Identity,Index,Integer,String,Text,UniqueConstraint,event,inspect,text
from sqlalchemy.orm import Mapped,Session,mapped_column
from app.db.base import Base,SoftDeleteMixin

class Questionnaire(SoftDeleteMixin,Base):
    __tablename__="questionnaires"
    __table_args__=(
        UniqueConstraint("id","configuration_id",name="uq_questionnaire_scope"),
        CheckConstraint("source_revision > 0",name="questionnaire_revision"),
        CheckConstraint("status IN ('draft','published')",name="questionnaire_status"),
        CheckConstraint("(status='draft' AND published_by IS NULL AND published_at IS NULL) OR (status='published' AND published_by IS NOT NULL AND published_at IS NOT NULL)",name="questionnaire_publication"),
        Index("uq_questionnaire_published_configuration","configuration_id",unique=True,
            postgresql_where=text("status='published' AND deleted_at IS NULL"),
            sqlite_where=text("status='published' AND deleted_at IS NULL")),)
    id:Mapped[int]=mapped_column(Integer,Identity(start=1),primary_key=True)
    job_id:Mapped[int]=mapped_column(ForeignKey("processing_jobs.id",ondelete="RESTRICT"),unique=True)
    configuration_id:Mapped[int]=mapped_column(ForeignKey("vacancy_configurations.id",ondelete="RESTRICT"),index=True)
    source_revision:Mapped[int]=mapped_column(Integer)
    created_by:Mapped[int]=mapped_column(ForeignKey("users.id",ondelete="RESTRICT"))
    status:Mapped[str]=mapped_column(String(16),default="draft",server_default="draft")
    stale_at_completion:Mapped[bool]=mapped_column(Boolean)
    published_by:Mapped[int|None]=mapped_column(ForeignKey("users.id",ondelete="RESTRICT"))
    published_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),sort_order=900)

class QuestionnaireItem(SoftDeleteMixin,Base):
    __tablename__="questionnaire_items"
    __table_args__=(
        ForeignKeyConstraint(["questionnaire_id","configuration_id"],["questionnaires.id","questionnaires.configuration_id"],ondelete="RESTRICT"),
        ForeignKeyConstraint(["rule_id","configuration_id"],["eligibility_rules.id","eligibility_rules.configuration_id"],ondelete="RESTRICT"),
        UniqueConstraint("questionnaire_id","rule_id","position",name="uq_questionnaire_rule_position"),
        UniqueConstraint("id","questionnaire_id","configuration_id",name="uq_questionnaire_item_answer_scope"),
        CheckConstraint("(kind='question' AND position BETWEEN 1 AND 5 AND combination IN ('all','any') AND combination IS NOT NULL) OR (kind='review_flag' AND position=0 AND combination IS NULL)",name="questionnaire_condition_group"),
        CheckConstraint("(kind='question' AND question IS NOT NULL AND length(trim(question))>0 AND review_reason IS NULL) OR (kind='review_flag' AND review_reason IS NOT NULL AND length(trim(review_reason))>0 AND question IS NULL)",name="questionnaire_item_kind"),)
    id:Mapped[int]=mapped_column(Integer,Identity(start=1),primary_key=True)
    questionnaire_id:Mapped[int]=mapped_column(Integer,index=True)
    configuration_id:Mapped[int]=mapped_column(Integer)
    rule_id:Mapped[int]=mapped_column(Integer)
    kind:Mapped[str]=mapped_column(String(16))
    question:Mapped[str|None]=mapped_column(Text)
    review_reason:Mapped[str|None]=mapped_column(Text)
    position:Mapped[int]=mapped_column(Integer,default=1,server_default="1")
    combination:Mapped[str|None]=mapped_column(String(8))

@event.listens_for(Session,"before_flush")
def preserve_questionnaires(db,*_):
    for record in list(db.dirty)+list(db.deleted):
        if not isinstance(record,(Questionnaire,QuestionnaireItem)) or not inspect(record).persistent:
            continue
        if record not in db.deleted and not db.is_modified(record):
            continue
        state=inspect(record)
        if isinstance(record,Questionnaire) and record not in db.deleted:
            changed={attr.key for attr in state.attrs if attr.history.has_changes()}
            old=state.attrs.status.history.deleted
            if old and old[0]=="draft" and record.status=="published" and record.published_by and record.published_at and changed<={"status","published_by","published_at","updated_at"}:
                continue
        raise ValueError("Questionnaire history is immutable; request a new draft")
