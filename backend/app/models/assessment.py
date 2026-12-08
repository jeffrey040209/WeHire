"""External assessment artifacts are isolated from screening and eligibility."""
from sqlalchemy import CheckConstraint, ForeignKey, Identity, Integer, JSON, LargeBinary, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, SoftDeleteMixin

class AssessmentSubmission(SoftDeleteMixin, Base):
    __tablename__ = "assessment_submissions"
    __table_args__ = (UniqueConstraint("application_id", "kind", "version", name="uq_assessment_version"),
        UniqueConstraint("application_id", "idempotency_key", name="uq_assessment_request"),
        CheckConstraint("kind IN ('disc','iq')", name="assessment_kind"),
        CheckConstraint("version > 0", name="assessment_version"),)
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="RESTRICT"), index=True)
    configuration_id: Mapped[int] = mapped_column(ForeignKey("vacancy_configurations.id", ondelete="RESTRICT"))
    kind: Mapped[str] = mapped_column(String(8))
    version: Mapped[int] = mapped_column(Integer)
    provider: Mapped[str] = mapped_column(String(32))
    uploaded_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    idempotency_key: Mapped[str] = mapped_column(String(128))

class AssessmentImage(SoftDeleteMixin, Base):
    __tablename__ = "assessment_images"
    __table_args__ = (UniqueConstraint("submission_id", "position", name="uq_assessment_image_position"),
        CheckConstraint("position BETWEEN 1 AND 3", name="assessment_image_position"),)
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    submission_id: Mapped[int] = mapped_column(ForeignKey("assessment_submissions.id", ondelete="RESTRICT"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    original_filename: Mapped[str] = mapped_column(String(255))
    media_type: Mapped[str] = mapped_column(String(40))
    size_bytes: Mapped[int] = mapped_column(Integer)
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)

class AssessmentImageContent(SoftDeleteMixin, Base):
    __tablename__ = "assessment_image_contents"
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    image_id: Mapped[int] = mapped_column(ForeignKey("assessment_images.id", ondelete="RESTRICT"), unique=True)
    file_bytes: Mapped[bytes] = mapped_column(LargeBinary)

class AssessmentExtraction(SoftDeleteMixin, Base):
    __tablename__ = "assessment_extractions"
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("processing_jobs.id", ondelete="RESTRICT"), unique=True)
    submission_id: Mapped[int] = mapped_column(ForeignKey("assessment_submissions.id", ondelete="RESTRICT"), index=True)
    data: Mapped[dict] = mapped_column(JSON().with_variant(JSONB,"postgresql"))

class AssessmentInterpretation(SoftDeleteMixin, Base):
    __tablename__ = "assessment_interpretations"
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    extraction_id: Mapped[int] = mapped_column(ForeignKey("assessment_extractions.id", ondelete="RESTRICT"), unique=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("processing_jobs.id", ondelete="RESTRICT"), unique=True)
    data: Mapped[dict] = mapped_column(JSON().with_variant(JSONB,"postgresql"))
