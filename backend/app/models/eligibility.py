"""Immutable application configuration bindings and candidate answer snapshots."""
from sqlalchemy import CheckConstraint,ForeignKey,ForeignKeyConstraint,Identity,Integer,String,Text,UniqueConstraint,JSON,event,inspect
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped,Session,mapped_column
from app.db.base import Base,SoftDeleteMixin


class ApplicationScreeningContext(SoftDeleteMixin,Base):
    __tablename__="application_screening_contexts"
    __table_args__=(
        UniqueConstraint("application_id",name="uq_application_screening_context"),
        UniqueConstraint("application_id","configuration_id",name="uq_application_context_scope"),
        ForeignKeyConstraint(["application_id","vacancy_id"],["applications.id","applications.vacancy_id"],ondelete="RESTRICT"),
        ForeignKeyConstraint(["configuration_id","vacancy_id"],["vacancy_configurations.id","vacancy_configurations.vacancy_id"],ondelete="RESTRICT"),
        CheckConstraint("basis IN ('self_application','first_resume','candidate_confirmation','legacy_resume','staff_external')",name="application_context_basis"),)
    id:Mapped[int]=mapped_column(Integer,Identity(start=1),primary_key=True)
    application_id:Mapped[int]=mapped_column(Integer)
    vacancy_id:Mapped[int]=mapped_column(Integer)
    configuration_id:Mapped[int]=mapped_column(Integer)
    bound_by:Mapped[int]=mapped_column(ForeignKey("users.id",ondelete="RESTRICT"))
    basis:Mapped[str]=mapped_column(String(32))


class EligibilitySubmission(SoftDeleteMixin,Base):
    __tablename__="eligibility_submissions"
    __table_args__=(
        ForeignKeyConstraint(["application_id","configuration_id"],["application_screening_contexts.application_id","application_screening_contexts.configuration_id"],ondelete="RESTRICT"),
        ForeignKeyConstraint(["questionnaire_id","configuration_id"],["questionnaires.id","questionnaires.configuration_id"],ondelete="RESTRICT"),
        UniqueConstraint("application_id","sequence",name="uq_eligibility_sequence"),
        UniqueConstraint("application_id","idempotency_key",name="uq_eligibility_request"),
        UniqueConstraint("id","questionnaire_id","configuration_id",name="uq_eligibility_submission_scope"),
        CheckConstraint("sequence>0",name="eligibility_sequence"),)
    id:Mapped[int]=mapped_column(Integer,Identity(start=1),primary_key=True)
    application_id:Mapped[int]=mapped_column(Integer,index=True)
    configuration_id:Mapped[int]=mapped_column(Integer)
    questionnaire_id:Mapped[int]=mapped_column(Integer)
    previous_submission_id:Mapped[int|None]=mapped_column(ForeignKey("eligibility_submissions.id",ondelete="RESTRICT"))
    sequence:Mapped[int]=mapped_column(Integer)
    submitted_by:Mapped[int]=mapped_column(ForeignKey("users.id",ondelete="RESTRICT"))
    idempotency_key:Mapped[str]=mapped_column(String(128))
    request_data:Mapped[dict]=mapped_column(JSON().with_variant(JSONB,"postgresql"))
    evaluation:Mapped[dict]=mapped_column(JSON().with_variant(JSONB,"postgresql"))


class CandidateMandatoryAnswer(SoftDeleteMixin,Base):
    __tablename__="candidate_mandatory_answers"
    __table_args__=(
        ForeignKeyConstraint(["submission_id","questionnaire_id","configuration_id"],["eligibility_submissions.id","eligibility_submissions.questionnaire_id","eligibility_submissions.configuration_id"],ondelete="RESTRICT"),
        ForeignKeyConstraint(["question_id","questionnaire_id","configuration_id"],["questionnaire_items.id","questionnaire_items.questionnaire_id","questionnaire_items.configuration_id"],ondelete="RESTRICT"),
        UniqueConstraint("submission_id","question_id",name="uq_candidate_mandatory_answer"),
        CheckConstraint("answer IN ('yes','no','need_to_discuss')",name="candidate_mandatory_answer_enum"),
        CheckConstraint("note IS NULL OR (length(trim(note)) > 0 AND length(note) <= 1000)",name="candidate_mandatory_answer_note"),)
    id:Mapped[int]=mapped_column(Integer,Identity(start=1),primary_key=True)
    submission_id:Mapped[int]=mapped_column(Integer,index=True)
    questionnaire_id:Mapped[int]=mapped_column(Integer)
    configuration_id:Mapped[int]=mapped_column(Integer)
    question_id:Mapped[int]=mapped_column(Integer)
    answer:Mapped[str]=mapped_column(String(24))
    # Optional explanation for HR ("No, I can start on 15 April"); never changes met / not met.
    note:Mapped[str|None]=mapped_column(Text,nullable=True)


@event.listens_for(Session,"before_flush")
def retain_answer_history(db,*_):
    for record in list(db.dirty)+list(db.deleted):
        if isinstance(record,(ApplicationScreeningContext,EligibilitySubmission,CandidateMandatoryAnswer)) and inspect(record).persistent:
            if record in db.deleted or db.is_modified(record):
                raise ValueError("Application context and answer history are immutable; submit a new answer snapshot")
