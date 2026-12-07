"""Bounded indexing task; saved results are published only under the current lease."""
from app.core.config import get_settings
from app.crud import library as store, jobs as job_store
from app.schemas.library import IndexResult, IndexSnapshot
from app.services import library, rag_providers, audit
from app.services.document_processing import parse_original, ProcessingError
from app.services.rag_chunking import chunks
from app.services.rag_accounting import call_embedding, validate_vectors


def process(context, snapshot):
    recorder = getattr(context, "llm_recorder", None)
    if recorder is None: raise ProcessingError("rag_inputs_unavailable")
    with context.data_sessions() as db:
        # Owner comes from the immutable job's requester, not a caller-supplied payload.
        job = job_store.get(db, recorder.lease.job_id)
        user_id = job.requested_by_id
        library.owned(db, snapshot.document_id, user_id)
        version = store.version(db, snapshot.version_id)
        if version is None or version.document_id != snapshot.document_id: raise ProcessingError("rag_inputs_unavailable")
        data = store.content(db, snapshot.version_id)
    context.check()
    limits = {k: snapshot.limits[k] for k in ("kind", "max_bytes", "max_pages", "max_uncompressed", "max_chars")}
    parsed = parse_original(data, limits, snapshot.limits["parse_timeout"])
    context.check()
    if parsed.status == "extraction_failed" or parsed.truncated: raise ProcessingError("rag_parse_failed")
    try:
        source_chunks = chunks(parsed.segments, snapshot.profile["chunk_size"], snapshot.profile["chunk_overlap"], snapshot.limits["max_chunks"])
    except ValueError: raise ProcessingError("rag_parse_failed") from None
    if parsed.empty_pages or parsed.status in {"needs_ocr", "partial_text"}:
        return IndexResult(version_id=snapshot.version_id, status="needs_ocr", chunks=source_chunks).model_dump()
    if not source_chunks: raise ProcessingError("rag_parse_failed")
    settings = get_settings()
    provider = rag_providers.embedding_provider(settings)
    if not rag_providers.embedding_configured(settings) or provider is None or rag_providers.profile(settings) != snapshot.profile:
        return IndexResult(version_id=snapshot.version_id, status="awaiting_configuration", chunks=source_chunks).model_dump()
    vectors = []
    for start in range(0, len(source_chunks), 32):
        context.check()
        batch = source_chunks[start:start+32]
        vectors.extend(call_embedding(provider, [c.text for c in batch], snapshot.profile, context, user_id))
    return IndexResult(version_id=snapshot.version_id, status="ready", chunks=source_chunks, vectors=vectors).model_dump()


def finish(db, job, result):
    snapshot = IndexSnapshot.model_validate(job.payload)
    result = IndexResult.model_validate(result)
    doc = store.document(db, snapshot.document_id, job.requested_by_id, lock=True)
    version = store.version(db, snapshot.version_id)
    if (doc is None or version is None or version.document_id != doc.id or result.version_id != version.id
            or doc.revision != snapshot.version or version.latest_job_id != job.id):
        return IndexResult(version_id=snapshot.version_id, status="superseded").model_dump()
    prior = store.index_for_job(db, job.id)
    if prior: return IndexResult(version_id=version.id, status=prior.status).model_dump()
    if result.status == "ready":
        validate_vectors(result.vectors, len(result.chunks), snapshot.profile["dimensions"])
        if not result.chunks: raise ProcessingError("rag_invalid_vectors")
    elif result.vectors: raise ProcessingError("rag_invalid_vectors")
    index = store.create_index(db, version_id=version.id, job_id=job.id, profile=snapshot.profile, status=result.status)
    for offset, source in enumerate(result.chunks):
        chunk = store.create_chunk(db, index_id=index.id, **source.model_dump())
        if result.status == "ready":
            store.create_embedding(db, chunk_id=chunk.id, dimensions=snapshot.profile["dimensions"], vector=result.vectors[offset])
    store.change(version, status=result.status, active_index_job_id=job.id if result.status == "ready" else None)
    audit.record(db, "library.indexed", actor_id=job.requested_by_id, job_id=job.id)
    # Private source text lives in chunks, not duplicated into the workflow result.
    return IndexResult(version_id=version.id, status=result.status).model_dump()
