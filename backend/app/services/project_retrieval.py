"""Selected-document exact vector retrieval with authorisation before and after model calls.

Documents are searched either as their owner (the private library) or, with vacancy_id, as a member of a
vacancy whose Knowledge Base shares them.
"""
import time
from types import SimpleNamespace
from sqlalchemy import select
from app.core.config import get_settings
from app.db.session import session_scope
from app.crud import library as store, vacancies as vacancy_store
from app.models import LibraryDocument, VacancyKnowledgeDocument
from app.services import library, rag_providers, audit
from app.services import rag_accounting
from app.services.rag_chunking import tokenizer
from app.workers import handlers


def readable(db, identifier, user_id, vacancy_id=None):
    """The document if the user may search it: their own, or one shared on a vacancy they are assigned to."""
    if vacancy_id is None:
        return library.owned(db, identifier, user_id)
    library.staff(db, user_id)
    shared = vacancy_store.scoped_vacancy(db, vacancy_id, user_id) is not None and db.scalar(
        select(VacancyKnowledgeDocument.id).where(VacancyKnowledgeDocument.vacancy_id == vacancy_id,
                                                  VacancyKnowledgeDocument.document_id == identifier))
    document = db.get(LibraryDocument, identifier) if shared else None
    if document is None:
        raise library.LibraryError(404, "Document not found")
    return document


def permitted(db, user_id, selected, profile, vacancy_id=None):
    library.staff(db, user_id)
    if len(set(selected)) != len(selected) or any(isinstance(i, bool) or i <= 0 for i in selected):
        raise library.LibraryError(422, "Select unique document IDs")
    bindings = {}
    for identifier in selected:
        doc = readable(db, identifier, user_id, vacancy_id)
        version = store.versions(db, doc.id)[0]
        index = store.index_for_job(db, version.active_index_job_id) if version.active_index_job_id else None
        if version.status != "ready" or index is None or index.profile != profile:
            raise library.LibraryError(409, "Selected documents require indexing with the current embedding configuration")
        bindings[identifier] = (version.id, version.active_index_job_id)
    return bindings


def retrieve(db, user_id, request, *, context=None, vacancy_id=None):
    settings = get_settings()
    selected = request.document_ids
    profile = rag_providers.profile(settings)
    # Reject unauthorised selections before configuration errors, search or provider calls.
    library.staff(db, user_id)
    for identifier in selected: readable(db, identifier, user_id, vacancy_id)
    provider = rag_providers.embedding_provider(settings)
    reranker = rag_providers.reranking_provider(settings) if settings.rag_rerank_enabled else None
    if not rag_providers.embedding_configured(settings) or provider is None:
        raise library.LibraryError(503, "Embedding model, dimensions and provider adapter are not configured")
    if settings.rag_rerank_enabled and (not settings.rerank_model or not settings.rerank_provider or reranker is None):
        raise library.LibraryError(503, "Reranking is enabled but its model/provider adapter is not configured")
    binding = permitted(db, user_id, selected, profile, vacancy_id)
    # Close the read transaction before an external query-embedding call.
    db.rollback()
    if context is None:
        deadline = time.monotonic() + settings.local_model_timeout_seconds
        def check():
            if time.monotonic() >= deadline: raise TimeoutError()
        context = SimpleNamespace(check=check, data_sessions=session_scope, deadline=deadline)
    try:
        vector = rag_accounting.call_embedding(provider, [request.query], profile, context, user_id, input_type="query")[0]
    except handlers.TransientTaskError:
        raise library.LibraryError(503, "Local embedding service is busy or unavailable; retry later") from None
    if permitted(db, user_id, selected, profile, vacancy_id) != binding:
        raise library.LibraryError(409, "Documents changed during retrieval; retry with current inputs")
    if db.bind.dialect.name != "postgresql": raise library.LibraryError(503, "Vector search requires PostgreSQL/pgvector")
    rows = store.search(db, None if vacancy_id else user_id, selected, vector, profile, settings.rag_retrieval_top_k)
    candidates = [{"document_id": v.document_id, "version_id": v.id, "version": v.version,
        "filename": v.original_filename, "chunk_id": c.id, "segment_key": c.segment_key,
        "location": c.location, "page": c.page, "start_char": c.start_char, "end_char": c.end_char,
        "text": c.text, "similarity": 1-float(distance)} for c, v, distance in rows]
    db.rollback()  # Optional reranking must not hold a database transaction either.
    if reranker:
        order = reranker.rank(request.query, [row["text"] for row in candidates], context=context)
        if (any(type(i) is not int for i in order) or len(order) != len(candidates)
                or set(order) != set(range(len(candidates)))):
            raise library.LibraryError(502, "Invalid reranker output")
        candidates = [candidates[i] for i in order]
    context.check()
    if permitted(db, user_id, selected, profile, vacancy_id) != binding:
        raise library.LibraryError(409, "Documents changed during retrieval; retry with current inputs")
    items = []
    budget = settings.rag_context_max_tokens
    for candidate in candidates[:settings.rag_final_top_n]:
        tokens = tokenizer().encode(candidate["text"], disallowed_special=())
        if len(tokens) > budget: continue
        budget -= len(tokens)
        items.append(candidate)
    audit.record(db, "library.retrieved", actor_id=user_id)
    db.commit()
    return {"items": items, "context_tokens": settings.rag_context_max_tokens-budget,
        "similarity_is_confidence": False, "reranked": bool(reranker)}
