"""Versioned originals, separate binary content and idempotent upload receipts."""
from sqlalchemy import CheckConstraint,ForeignKey,Identity,Integer,LargeBinary,String,Text,Boolean,UniqueConstraint
from sqlalchemy.orm import Mapped,mapped_column
from app.db.base import Base,SoftDeleteMixin


class Document(SoftDeleteMixin,Base):
    __tablename__="documents"
    __table_args__=(UniqueConstraint("application_id","version",name="uq_document_application_version"),
        CheckConstraint("version > 0 AND size_bytes > 0",name="document_positive_values"),
        CheckConstraint("file_type IN ('pdf','docx')",name="document_type"),)
    id:Mapped[int]=mapped_column(Integer,Identity(start=1),primary_key=True)
    application_id:Mapped[int]=mapped_column(ForeignKey("applications.id",ondelete="RESTRICT"),index=True)
    configuration_id:Mapped[int]=mapped_column(ForeignKey("vacancy_configurations.id",ondelete="RESTRICT"))
    version:Mapped[int]=mapped_column(Integer)
    original_filename:Mapped[str]=mapped_column(String(255))
    file_type:Mapped[str]=mapped_column(String(8))
    media_type:Mapped[str]=mapped_column(String(100))
    size_bytes:Mapped[int]=mapped_column(Integer)
    uploaded_by:Mapped[int]=mapped_column(ForeignKey("users.id",ondelete="RESTRICT"))
    validation_version:Mapped[str]=mapped_column(String(32))
    security_status:Mapped[str]=mapped_column(String(32))
    text_status:Mapped[str]=mapped_column(String(32))
    text_truncated:Mapped[bool]=mapped_column(Boolean)
    extraction_version:Mapped[str]=mapped_column(String(32))


class DocumentContent(SoftDeleteMixin,Base):
    __tablename__="document_contents"
    id:Mapped[int]=mapped_column(Integer,Identity(start=1),primary_key=True)
    document_id:Mapped[int]=mapped_column(ForeignKey("documents.id",ondelete="RESTRICT"),unique=True)
    file_bytes:Mapped[bytes]=mapped_column(LargeBinary)
    extracted_text:Mapped[str|None]=mapped_column(Text)


class ResumeUploadReceipt(SoftDeleteMixin,Base):
    __tablename__="resume_upload_receipts"
    __table_args__=(UniqueConstraint("application_id","idempotency_key",name="uq_resume_upload_key"),)
    id:Mapped[int]=mapped_column(Integer,Identity(start=1),primary_key=True)
    application_id:Mapped[int]=mapped_column(ForeignKey("applications.id",ondelete="RESTRICT"))
    document_id:Mapped[int]=mapped_column(ForeignKey("documents.id",ondelete="RESTRICT"))
    uploaded_by:Mapped[int]=mapped_column(ForeignKey("users.id",ondelete="RESTRICT"))
    idempotency_key:Mapped[str]=mapped_column(String(128))
    submitted_filename:Mapped[str]=mapped_column(String(255))


class DocumentPhoto(SoftDeleteMixin,Base):
    """Candidate photo found in a resume version (rules only); image is NULL when none was found."""
    __tablename__="document_photos"
    id:Mapped[int]=mapped_column(Integer,Identity(start=1),primary_key=True)
    document_id:Mapped[int]=mapped_column(ForeignKey("documents.id",ondelete="RESTRICT"),unique=True)
    image:Mapped[bytes|None]=mapped_column(LargeBinary)
    extraction_version:Mapped[str]=mapped_column(String(32))
