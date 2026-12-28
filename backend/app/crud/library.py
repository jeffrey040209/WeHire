"""RAG persistence only; services own permissions and transaction boundaries."""
from sqlalchemy import select, func, update
from app.models.library import (LibraryDocument, LibraryVersion, LibraryContent, LibraryReceipt,
    LibraryIndex, LibraryChunk, LibraryEmbedding, LibraryModelCall)
from app.models import ProcessingJob, User


def user(db, identifier, lock=False):
    query = select(User).where(User.id == identifier, User.is_active.is_(True))
    return db.scalar(query.with_for_update() if lock else query)


def document(db, identifier, owner, lock=False):
    query = select(LibraryDocument).where(LibraryDocument.id == identifier, LibraryDocument.owner_id == owner)
    return db.scalar(query.with_for_update().execution_options(populate_existing=True) if lock else query)


def locked(db, identifier):
    """Lock a document whose access was checked elsewhere (a vacancy's Knowledge Base)."""
    return db.scalar(select(LibraryDocument).where(LibraryDocument.id == identifier).with_for_update()
                     .execution_options(populate_existing=True))


def version(db, identifier):
    return db.get(LibraryVersion, identifier)


def versions(db, identifier):
    return list(db.scalars(select(LibraryVersion).where(LibraryVersion.document_id == identifier).order_by(LibraryVersion.version.desc())))


def files(db, owner, limit, offset):
    query = select(LibraryDocument).where(LibraryDocument.owner_id == owner)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    return list(db.scalars(query.order_by(LibraryDocument.id.desc()).limit(limit).offset(offset))), total


def content(db, version_id):
    return db.scalar(select(LibraryContent.file_bytes).where(LibraryContent.version_id == version_id))


def receipt(db, owner, key):
    return db.scalar(select(LibraryReceipt).where(LibraryReceipt.owner_id == owner, LibraryReceipt.request_key == key).execution_options(include_deleted=True))


def add(db, entity_class, **values):
    row = entity_class(**values)
    db.add(row)
    db.flush()
    return row


def create_document(db, **values):
    return add(db, LibraryDocument, **values)
def create_version(db, **values):
    return add(db, LibraryVersion, **values)
def create_content(db, **values):
    return add(db, LibraryContent, **values)
def create_receipt(db, **values):
    return add(db, LibraryReceipt, **values)
def create_index(db, **values):
    return add(db, LibraryIndex, **values)
def create_chunk(db, **values):
    return add(db, LibraryChunk, **values)
def create_embedding(db, **values):
    return add(db, LibraryEmbedding, **values)
def create_call(db, **values):
    return add(db, LibraryModelCall, **values)


def change(row, **values):
    for key, value in values.items():
        setattr(row, key, value)


def index_for_job(db, job_id):
    return db.scalar(select(LibraryIndex).where(LibraryIndex.job_id == job_id))


def source_chunks(db, index_id):
    return list(db.scalars(select(LibraryChunk).where(LibraryChunk.index_id == index_id).order_by(LibraryChunk.ordinal)))


def history(db, doc_id):
    return list(db.scalars(select(ProcessingJob).where(ProcessingJob.task_type == "library.index",
        ProcessingJob.payload["document_id"].as_integer() == doc_id).order_by(ProcessingJob.id.desc()).limit(30)))


def call(db, identifier):
    return db.get(LibraryModelCall, identifier)


def search(db, owner, selected, query_vector, profile, limit):
    """Nearest chunks of the selected documents; owner None searches documents the caller was already
    authorised to read through a vacancy."""
    distance = LibraryEmbedding.vector.cosine_distance(query_vector)
    owned = [LibraryDocument.owner_id == owner] if owner is not None else []
    return list(db.execute(select(LibraryChunk, LibraryVersion, distance.label("distance"))
        .join(LibraryEmbedding, LibraryEmbedding.chunk_id == LibraryChunk.id)
        .join(LibraryIndex, LibraryIndex.id == LibraryChunk.index_id)
        .join(LibraryVersion, LibraryVersion.id == LibraryIndex.version_id)
        .join(LibraryDocument, LibraryDocument.id == LibraryVersion.document_id)
        .where(*owned, LibraryDocument.id.in_(selected),
            LibraryVersion.version == LibraryDocument.revision,
            LibraryVersion.active_index_job_id == LibraryIndex.job_id, LibraryVersion.status == "ready",
            LibraryIndex.profile == profile, LibraryEmbedding.dimensions == profile["dimensions"])
        .order_by(distance, LibraryChunk.id).limit(limit)))


def calls_for_job(db, job_id):
    return list(db.scalars(select(LibraryModelCall).where(LibraryModelCall.job_id == job_id).order_by(LibraryModelCall.id)))


def interrupt_calls(db, job_id, attempt):
    db.execute(update(LibraryModelCall).where(LibraryModelCall.job_id == job_id,
        LibraryModelCall.attempt == attempt, LibraryModelCall.status == "started")
        .values(status="interrupted", error_code="rag_embedding_failed"))
