"""Built-in DISC responses are separate from screening and external report artifacts."""
from sqlalchemy import ForeignKey, Identity, Integer, JSON, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, SoftDeleteMixin


class BuiltinDiscSubmission(SoftDeleteMixin, Base):
    __tablename__ = "builtin_disc_submissions"
    __table_args__ = (UniqueConstraint("application_id"),)
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="RESTRICT"), index=True)
    configuration_id: Mapped[int] = mapped_column(ForeignKey("vacancy_configurations.id", ondelete="RESTRICT"))
    submitted_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    questionnaire_id: Mapped[str] = mapped_column(String(64))
    idempotency_key: Mapped[str] = mapped_column(String(128))
    questionnaire: Mapped[dict] = mapped_column(JSON().with_variant(JSONB, "postgresql"))
    answers: Mapped[list] = mapped_column(JSON().with_variant(JSONB, "postgresql"))


class BuiltinDiscDraft(SoftDeleteMixin, Base):
    """Unfinished answers the candidate can resume; retired when the final response is submitted."""
    __tablename__ = "builtin_disc_drafts"
    __table_args__ = (UniqueConstraint("application_id"),)
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="RESTRICT"), index=True)
    questionnaire_id: Mapped[str] = mapped_column(String(64))
    answers: Mapped[list] = mapped_column(JSON().with_variant(JSONB, "postgresql"))


class BuiltinDiscReport(SoftDeleteMixin, Base):
    __tablename__ = "builtin_disc_reports"
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    submission_id: Mapped[int] = mapped_column(ForeignKey("builtin_disc_submissions.id", ondelete="RESTRICT"), unique=True)
    mapping: Mapped[dict] = mapped_column(JSON().with_variant(JSONB, "postgresql"))
    scores: Mapped[dict] = mapped_column(JSON().with_variant(JSONB, "postgresql"))
    job_id: Mapped[int | None] = mapped_column(ForeignKey("processing_jobs.id", ondelete="RESTRICT"), nullable=True)
    commentary: Mapped[dict | None] = mapped_column(JSON().with_variant(JSONB, "postgresql"), nullable=True)


class BuiltinDiscRoleFit(SoftDeleteMixin, Base):
    """Staff-only reading of the DISC result that counts for one application, against that application's role.
    Kept per application because one DISC result is reused across roles."""
    __tablename__ = "builtin_disc_role_fits"
    __table_args__ = (UniqueConstraint("application_id", "submission_id"),)
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="RESTRICT"), index=True)
    submission_id: Mapped[int] = mapped_column(ForeignKey("builtin_disc_submissions.id", ondelete="RESTRICT"))
    configuration_id: Mapped[int] = mapped_column(ForeignKey("vacancy_configurations.id", ondelete="RESTRICT"))
    job_id: Mapped[int | None] = mapped_column(ForeignKey("processing_jobs.id", ondelete="RESTRICT"), nullable=True)
    fit: Mapped[dict | None] = mapped_column(JSON().with_variant(JSONB, "postgresql"), nullable=True)
