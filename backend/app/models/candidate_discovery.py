"""Separate professional-evidence vectors; original facts/sources remain immutable."""
from sqlalchemy import CheckConstraint, ForeignKey, Identity, Integer, JSON, Text, UniqueConstraint, event, inspect
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column
from pgvector.sqlalchemy import Vector
from app.db.base import Base, SoftDeleteMixin


class CandidateEvidenceIndex(SoftDeleteMixin, Base):
    __tablename__ = "candidate_evidence_indexes"
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    extraction_id: Mapped[int] = mapped_column(ForeignKey("evidence_extractions.id", ondelete="RESTRICT"), index=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("processing_jobs.id", ondelete="RESTRICT"), unique=True)
    profile: Mapped[dict] = mapped_column(JSON().with_variant(JSONB, "postgresql"))


class CandidateEvidenceChunk(SoftDeleteMixin, Base):
    __tablename__ = "candidate_evidence_chunks"
    __table_args__ = (
        UniqueConstraint("index_id", "ordinal"),
        CheckConstraint("dimensions > 0 AND ordinal > 0", name="candidate_chunk_positive"),
        CheckConstraint("vector_dims(vector) = dimensions", name="candidate_vector_dimensions").ddl_if(dialect="postgresql"),
    )
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    index_id: Mapped[int] = mapped_column(ForeignKey("candidate_evidence_indexes.id", ondelete="RESTRICT"), index=True)
    fact_id: Mapped[int] = mapped_column(ForeignKey("candidate_evidence.id", ondelete="RESTRICT"))
    ordinal: Mapped[int] = mapped_column(Integer)
    source_ids: Mapped[list] = mapped_column(JSON().with_variant(JSONB, "postgresql"))
    text: Mapped[str] = mapped_column(Text)
    dimensions: Mapped[int] = mapped_column(Integer)
    vector: Mapped[list] = mapped_column(Vector())


@event.listens_for(Session, "before_flush")
def preserve_candidate_index_history(db, *_):
    for row in list(db.dirty) + list(db.deleted):
        if isinstance(row, (CandidateEvidenceIndex, CandidateEvidenceChunk)) and inspect(row).persistent:
            if row in db.deleted or db.is_modified(row):
                raise ValueError("Candidate evidence index history is immutable")
