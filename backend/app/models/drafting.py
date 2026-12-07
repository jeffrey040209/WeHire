from datetime import datetime
from sqlalchemy import DateTime, ForeignKey, Identity, Integer, JSON, event, inspect
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column
from app.db.base import Base, SoftDeleteMixin


class VacancyDraftApplication(SoftDeleteMixin, Base):
    __tablename__ = "vacancy_draft_applications"
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("processing_jobs.id", ondelete="RESTRICT"), unique=True)
    configuration_id: Mapped[int] = mapped_column(ForeignKey("vacancy_configurations.id", ondelete="RESTRICT"))
    applied_revision: Mapped[int] = mapped_column(Integer)
    applied_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))


class InterviewQuestionSet(SoftDeleteMixin, Base):
    __tablename__ = "interview_question_sets"
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("processing_jobs.id", ondelete="RESTRICT"), unique=True)
    configuration_id: Mapped[int] = mapped_column(ForeignKey("vacancy_configurations.id", ondelete="RESTRICT"), index=True)
    application_id: Mapped[int | None] = mapped_column(ForeignKey("applications.id", ondelete="RESTRICT"))
    data: Mapped[dict] = mapped_column(JSON().with_variant(JSONB, "postgresql"))
    saved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    saved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), sort_order=950)


@event.listens_for(Session, "before_flush")
def preserve_drafting_history(db, *_):
    for row in list(db.dirty) + list(db.deleted):
        if not inspect(row).persistent:
            continue
        if isinstance(row, VacancyDraftApplication) and (row in db.deleted or db.is_modified(row)):
            raise ValueError("Draft application receipts are immutable")
        if isinstance(row, InterviewQuestionSet) and (row in db.deleted or any(
                inspect(row).attrs[k].history.has_changes() for k in ("job_id", "configuration_id", "application_id", "data"))):
            raise ValueError("Interview draft history is immutable")
