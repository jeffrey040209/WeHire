"""Staff-owned RAG files are separate from candidate resume storage."""
from sqlalchemy import CheckConstraint, ForeignKey, Identity, Integer, JSON, LargeBinary, String, Text, UniqueConstraint, event, inspect
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, Session
from pgvector.sqlalchemy import Vector
from app.db.base import Base, SoftDeleteMixin


class LibraryDocument(SoftDeleteMixin, Base):
    __tablename__ = "library_documents"
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    revision: Mapped[int] = mapped_column(Integer, default=1)


class LibraryVersion(SoftDeleteMixin, Base):
    __tablename__ = "library_versions"
    __table_args__ = (
        UniqueConstraint("document_id", "version", name="uq_library_version"),
        CheckConstraint("version > 0 AND size_bytes > 0", name="library_positive"),
        CheckConstraint("file_type IN ('pdf','docx')", name="library_file_type"),
    )
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("library_documents.id", ondelete="RESTRICT"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    original_filename: Mapped[str] = mapped_column(String(255))
    file_type: Mapped[str] = mapped_column(String(8))
    size_bytes: Mapped[int] = mapped_column(Integer)
    uploaded_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    status: Mapped[str] = mapped_column(String(40), default="uploaded")
    latest_job_id: Mapped[int | None] = mapped_column(ForeignKey("processing_jobs.id", ondelete="RESTRICT"))
    active_index_job_id: Mapped[int | None] = mapped_column(ForeignKey("processing_jobs.id", ondelete="RESTRICT"))


class LibraryContent(SoftDeleteMixin, Base):
    __tablename__ = "library_contents"
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    version_id: Mapped[int] = mapped_column(ForeignKey("library_versions.id", ondelete="RESTRICT"), unique=True)
    file_bytes: Mapped[bytes] = mapped_column(LargeBinary)


class LibraryReceipt(SoftDeleteMixin, Base):
    __tablename__ = "library_receipts"
    __table_args__ = (UniqueConstraint("owner_id", "request_key", name="uq_library_upload_request"),)
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    request_key: Mapped[str] = mapped_column(String(128))
    version_id: Mapped[int] = mapped_column(ForeignKey("library_versions.id", ondelete="RESTRICT"))
    request_scope: Mapped[str] = mapped_column(String(100))


class LibraryIndex(SoftDeleteMixin, Base):
    __tablename__ = "library_indexes"
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    version_id: Mapped[int] = mapped_column(ForeignKey("library_versions.id", ondelete="RESTRICT"), index=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("processing_jobs.id", ondelete="RESTRICT"), unique=True)
    profile: Mapped[dict] = mapped_column(JSON().with_variant(JSONB, "postgresql"))
    status: Mapped[str] = mapped_column(String(40))


class LibraryChunk(SoftDeleteMixin, Base):
    __tablename__ = "library_chunks"
    __table_args__ = (UniqueConstraint("index_id", "ordinal", name="uq_library_chunk"),)
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    index_id: Mapped[int] = mapped_column(ForeignKey("library_indexes.id", ondelete="RESTRICT"), index=True)
    ordinal: Mapped[int] = mapped_column(Integer)
    segment_key: Mapped[str] = mapped_column(String(7))
    location: Mapped[str] = mapped_column(String(1000))
    page: Mapped[int | None] = mapped_column(Integer)
    start_char: Mapped[int] = mapped_column(Integer)
    end_char: Mapped[int] = mapped_column(Integer)
    token_count: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)


class LibraryEmbedding(SoftDeleteMixin, Base):
    __tablename__ = "library_embeddings"
    __table_args__ = (CheckConstraint("dimensions > 0", name="library_dimensions"),
        CheckConstraint("vector_dims(vector) = dimensions", name="library_vector_dimensions").ddl_if(dialect="postgresql"),)
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    chunk_id: Mapped[int] = mapped_column(ForeignKey("library_chunks.id", ondelete="RESTRICT"), unique=True)
    dimensions: Mapped[int] = mapped_column(Integer)
    # No dimensions are assumed. Fixed-dimension ANN indexes wait for model selection.
    vector: Mapped[list] = mapped_column(Vector())


class LibraryModelCall(SoftDeleteMixin, Base):
    __tablename__ = "library_model_calls"
    id: Mapped[int] = mapped_column(Integer, Identity(start=1), primary_key=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    job_id: Mapped[int | None] = mapped_column(ForeignKey("processing_jobs.id", ondelete="RESTRICT"), index=True)
    attempt: Mapped[int | None] = mapped_column(Integer)
    purpose: Mapped[str] = mapped_column(String(16))
    provider: Mapped[str] = mapped_column(String(100))
    model: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(24))
    error_code: Mapped[str | None] = mapped_column(String(40))
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    total_tokens: Mapped[int | None] = mapped_column(Integer)


@event.listens_for(Session, "before_flush")
def preserve_library_history(db, *_):
    for row in list(db.dirty) + list(db.deleted):
        if isinstance(row, (LibraryContent, LibraryReceipt, LibraryIndex, LibraryChunk, LibraryEmbedding)) and inspect(row).persistent:
            if row in db.deleted or db.is_modified(row):
                raise ValueError("Library source and index history is immutable")
        if isinstance(row, LibraryVersion) and inspect(row).persistent:
            fields = ("document_id", "version", "original_filename", "file_type", "size_bytes", "uploaded_by")
            if row in db.deleted or any(inspect(row).attrs[k].history.has_changes() for k in fields):
                raise ValueError("Original document version metadata is immutable")
