"""Built-in timed IQ test: the server owns the clock, the answer key and the score."""
from datetime import datetime
from sqlalchemy import DateTime, ForeignKey, Identity, Integer, JSON, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, SoftDeleteMixin


class BuiltinIqSubmission(SoftDeleteMixin, Base):
    """Final answers and the score computed when they were received; never retaken."""
    __tablename__ = "builtin_iq_submissions"
    __table_args__ = (UniqueConstraint("application_id"),)
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="RESTRICT"), index=True)
    configuration_id: Mapped[int] = mapped_column(ForeignKey("vacancy_configurations.id", ondelete="RESTRICT"))
    submitted_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    questionnaire_id: Mapped[str] = mapped_column(String(64))
    idempotency_key: Mapped[str] = mapped_column(String(128))
    answers: Mapped[list] = mapped_column(JSON().with_variant(JSONB, "postgresql"))
    result: Mapped[dict] = mapped_column(JSON().with_variant(JSONB, "postgresql"))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class BuiltinIqDraft(SoftDeleteMixin, Base):
    """The running attempt: when the clock started and the answers saved so far."""
    __tablename__ = "builtin_iq_drafts"
    __table_args__ = (UniqueConstraint("application_id"),)
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="RESTRICT"), index=True)
    questionnaire_id: Mapped[str] = mapped_column(String(64))
    answers: Mapped[list] = mapped_column(JSON().with_variant(JSONB, "postgresql"))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
