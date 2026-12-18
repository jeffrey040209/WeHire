"""Staff intake receipts, separate from candidate portal identities."""
from sqlalchemy import ForeignKey, Identity, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, SoftDeleteMixin

class ExternalResumeReceipt(SoftDeleteMixin, Base):
    __tablename__ = "external_resume_receipts"
    __table_args__ = (
        UniqueConstraint("vacancy_id", "request_key", name="uq_external_resume_request"),
        Index("ix_external_resume_content", "vacancy_id", "content_hash"),
    )
    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    vacancy_id: Mapped[int] = mapped_column(ForeignKey("vacancies.id", ondelete="RESTRICT"))
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="RESTRICT"), unique=True)
    uploaded_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    request_key: Mapped[str] = mapped_column(String(64))
    content_hash: Mapped[str] = mapped_column(String(64))


class ExternalAssessmentInvite(SoftDeleteMixin, Base):
    __tablename__ = "external_assessment_invites"
    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="RESTRICT"), unique=True)
    token: Mapped[str] = mapped_column(String(43), unique=True)
