"""Append-only screening proposals; rubric totals are calculated by the backend."""
from sqlalchemy import Boolean, ForeignKey, ForeignKeyConstraint, Identity, Integer, JSON, event, inspect
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, Session
from app.db.base import Base, SoftDeleteMixin

class ScreeningResult(SoftDeleteMixin,Base):
    __tablename__="screening_results"
    __table_args__=(ForeignKeyConstraint(["application_id","configuration_id"],
        ["application_screening_contexts.application_id","application_screening_contexts.configuration_id"],ondelete="RESTRICT"),)
    id: Mapped[int]=mapped_column(Integer,Identity(start=1),primary_key=True)
    job_id: Mapped[int]=mapped_column(ForeignKey("processing_jobs.id",ondelete="RESTRICT"),unique=True)
    application_id: Mapped[int]=mapped_column(Integer,index=True)
    configuration_id: Mapped[int]=mapped_column(Integer)
    document_id: Mapped[int]=mapped_column(ForeignKey("documents.id",ondelete="RESTRICT"))
    document_version: Mapped[int]=mapped_column(Integer)
    extraction_id: Mapped[int]=mapped_column(ForeignKey("evidence_extractions.id",ondelete="RESTRICT"))
    superseded_at_completion: Mapped[bool]=mapped_column(Boolean)
    calculation: Mapped[dict]=mapped_column(JSON().with_variant(JSONB,"postgresql"))

@event.listens_for(Session,"before_flush")
def preserve_screening(db,*_):
    for record in list(db.dirty)+list(db.deleted):
        if isinstance(record,ScreeningResult) and inspect(record).persistent:
            if record in db.deleted or db.is_modified(record):raise ValueError("Screening history is immutable")
