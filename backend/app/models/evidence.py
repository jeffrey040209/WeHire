"""Immutable processing runs, backend-assigned segments and source-backed facts."""
from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Identity, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, SoftDeleteMixin

class EvidenceExtraction(SoftDeleteMixin, Base):
    __tablename__ = "evidence_extractions"
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("processing_jobs.id", ondelete="RESTRICT"), unique=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="RESTRICT"), index=True)
    document_version: Mapped[int] = mapped_column(Integer)
    parser_version: Mapped[str] = mapped_column(String(32))
    prompt_version: Mapped[str] = mapped_column(String(32))
    schema_version: Mapped[str] = mapped_column(String(32))
    provider: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(100))
    superseded_at_completion: Mapped[bool] = mapped_column(Boolean)

class EvidenceSource(SoftDeleteMixin, Base):
    __tablename__ = "evidence_sources"
    __table_args__ = (UniqueConstraint("extraction_id", "segment_key", name="uq_evidence_source_key"),
        UniqueConstraint("id", "extraction_id", name="uq_evidence_source_scope"),
        CheckConstraint("page IS NULL OR page > 0", name="evidence_source_page"),)
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    extraction_id: Mapped[int] = mapped_column(ForeignKey("evidence_extractions.id", ondelete="RESTRICT"), index=True)
    segment_key: Mapped[str] = mapped_column(String(7))
    location: Mapped[str] = mapped_column(String(1000))
    page: Mapped[int | None] = mapped_column(Integer)
    method: Mapped[str] = mapped_column(String(32))
    text: Mapped[str] = mapped_column(Text)

class CandidateEvidence(SoftDeleteMixin, Base):
    __tablename__ = "candidate_evidence"
    __table_args__ = (CheckConstraint("category IN ('skills','employment','projects','education')", name="evidence_category"),
        UniqueConstraint("extraction_id", "category", "ordinal", name="uq_evidence_ordinal"),)
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    extraction_id: Mapped[int] = mapped_column(ForeignKey("evidence_extractions.id", ondelete="RESTRICT"), index=True)
    category: Mapped[str] = mapped_column(String(32))
    ordinal: Mapped[int] = mapped_column(Integer)
    fields: Mapped[dict] = mapped_column(JSON().with_variant(JSONB, "postgresql"))
    # Quotes and source IDs are validated before this append-only record is inserted.
    citations: Mapped[list] = mapped_column(JSON().with_variant(JSONB, "postgresql"))


from sqlalchemy import event, inspect
from sqlalchemy.orm import Session

@event.listens_for(Session, "before_flush")
def preserve_evidence(db, *_):
    for record in list(db.dirty) + list(db.deleted):
        if isinstance(record,(EvidenceExtraction,EvidenceSource,CandidateEvidence)) and inspect(record).persistent:
            if record in db.deleted or db.is_modified(record):
                raise ValueError("Evidence history is immutable")
