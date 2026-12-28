"""Authorized historical evidence indexing/retrieval. No scoring or discovery automation."""
import json
import re
import time
from types import SimpleNamespace
from app.core.config import get_settings
from app.core.security import role_names
from app.crud import candidate_discovery as store, documents, jobs as job_store
from app.db.session import session_scope
from app.schemas.candidate_discovery import CandidateIndexResult, IndexedFact
from app.schemas.evidence import SourceSegment
from app.services import audit, jobs, rag_accounting, rag_providers
from app.services.document_processing import ProcessingError
from app.services.rag_chunking import tokenizer, chunks as token_chunks

# Only professional fields are eligible; never serialize raw source paragraphs or citation quotations.
FIELDS = {"skills": ("name",), "employment": ("title", "description"),
    "projects": ("name", "description", "technologies"), "education": ("qualification", "field")}


def clean(text):
    text = re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", "[redacted]", text)
    text = re.sub(r"(?:https?://|www\.)\S+", "[redacted]", text, flags=re.I)
    text = re.sub(r"(?<!\w)\+?\d[\d ()-]{7,}\d(?!\w)", "[redacted]", text)
    # Defensive suppression of sensitive labelled clauses accidentally extracted as professional facts.
    text = re.sub(r"(?i)\b(?:date of birth|dob|passport|national id|identity card|religion|marital status|"
        r"ethnicity|gender|home address|phone|mobile|email)\s*[:=][^.;\n]*", "[redacted]", text)
    return " ".join(text.split())


def profile(settings):
    return {"provider": settings.embedding_provider, "model": settings.embedding_model,
        "dimensions": settings.embedding_dimensions, "content": "professional_fact_allowlist",
        "tokenizer": "cl100k_base", "chunk_tokens": 256, "overlap": 32}


def staff(db, actor_id):
    if job_store.user(db, actor_id) is None or not role_names(db, actor_id).intersection({"hr", "hiring_manager"}):
        raise jobs.JobError(403, "Staff access required")


def binding(db, actor_id, extraction_id):
    staff(db, actor_id)
    result = store.binding(db, actor_id, extraction_id)
    if result is None:
        raise jobs.JobError(404, "Current authorized evidence not found")
    return dict(result)


def indexable(db, actor_id, extraction_id):
    """Whether the actor may index this resume now: a staff member on its vacancy, and it is the current read."""
    if job_store.user(db, actor_id) is None or not role_names(db, actor_id).intersection({"hr", "hiring_manager"}):
        return False
    return store.binding(db, actor_id, extraction_id) is not None


def fact_chunks(db, extraction_id):
    sources = store.sources(db, extraction_id)
    chunks = []
    seen = set()
    for fact in store.facts(db, extraction_id):
        refs = sorted({ref.get("source_id") for ref in fact.citations
            if type(ref.get("source_id")) is int and ref["source_id"] in sources})
        if not refs:
            continue
        fields = {key: fact.fields[key] for key in FIELDS.get(fact.category, ()) if fact.fields.get(key)}
        text = clean(fact.category + ": " + "; ".join(key + ": " + (
            ", ".join(value) if isinstance(value, list) else str(value)) for key, value in fields.items()))
        if not fields or text.casefold() in seen:
            continue
        seen.add(text.casefold())
        # Shared tokenizer windows preserve exact Unicode boundaries in sanitized professional text.
        for part in token_chunks([SourceSegment(key="s000001", location=f"evidence/fact/{fact.id}", text=text)], 256, 32):
            chunks.append(IndexedFact(fact_id=fact.id, source_ids=refs, text=part.text))
    if len(chunks) > 800:
        raise ProcessingError("source_limit")
    return chunks


def enqueue(db, actor_id, extraction_id, key, *, commit=False):
    source = binding(db, actor_id, extraction_id)
    # Serialize with extraction/upload completion; repeat the current-source check after taking locks.
    vacancy_job = SimpleNamespace(vacancy_id=source["vacancy_id"])
    job_store.lock_job_vacancy(db, vacancy_job)
    documents.application(db, source["application_id"], lock=True)
    source = binding(db, actor_id, extraction_id)
    settings = get_settings()
    payload = {"extraction_id": extraction_id, "profile": profile(settings)}
    fingerprint = jobs.digest(json.dumps(payload, sort_keys=True))
    job, created = job_store.insert_once(db, {"requested_by_id": actor_id,
        "vacancy_id": source["vacancy_id"], "application_id": source["application_id"],
        "task_type": "candidate.index", "payload": payload, "payload_hash": fingerprint,
        "idempotency_hash": jobs.digest(key), "max_attempts": settings.job_max_attempts,
        "status": "queued", "attempts": 0, "available_at": job_store.clock(db)})
    if job.deleted_at is not None or job.task_type != "candidate.index" or job.payload_hash != fingerprint:
        raise jobs.JobError(409, "Request key is reserved for another operation")
    audit.job_event(db, job, "job.enqueued" if created else "job.enqueue_replayed")
    result = {"id": job.id, "status": job.status, "replayed": not created}
    db.commit() if commit else db.flush()
    return result


def process(context, snapshot):
    with context.data_sessions() as db:
        job = job_store.get(db, context.llm_recorder.lease.job_id)
        actor_id = job.requested_by_id
        try:
            binding(db, actor_id, snapshot.extraction_id)
        except jobs.JobError:
            return CandidateIndexResult(extraction_id=snapshot.extraction_id, status="superseded").model_dump()
        chunks = fact_chunks(db, snapshot.extraction_id)
    settings = get_settings()
    provider = rag_providers.embedding_provider(settings)
    if profile(settings) != snapshot.profile or not rag_providers.embedding_configured(settings) or provider is None:
        return CandidateIndexResult(extraction_id=snapshot.extraction_id, status="awaiting_configuration").model_dump()
    if not chunks:
        return CandidateIndexResult(extraction_id=snapshot.extraction_id, status="empty").model_dump()
    vectors = []
    for start in range(0, len(chunks), 32):
        context.check()
        with context.data_sessions() as db:
            binding(db, actor_id, snapshot.extraction_id)
        vectors.extend(rag_accounting.call_embedding(provider, [chunk.text for chunk in chunks[start:start+32]],
            snapshot.profile, context, actor_id, purpose="candidate_index"))
    return CandidateIndexResult(extraction_id=snapshot.extraction_id, status="ready",
        chunks=chunks, vectors=vectors).model_dump()


def finish(db, job, data):
    result = CandidateIndexResult.model_validate(data)
    if result.extraction_id != job.payload["extraction_id"]:
        raise ProcessingError("invalid_payload")
    try:
        binding(db, job.requested_by_id, result.extraction_id)
    except jobs.JobError:
        return {"extraction_id": result.extraction_id, "status": "superseded"}
    if profile(get_settings()) != job.payload["profile"]:
        return {"extraction_id": result.extraction_id, "status": "superseded"}
    if result.status == "ready":
        expected = fact_chunks(db, result.extraction_id)
        if expected != result.chunks or not expected:
            raise ProcessingError("invalid_payload")
        rag_accounting.validate_vectors(result.vectors, len(expected), job.payload["profile"]["dimensions"])
        if store.index_for_job(db, job.id) is None:
            store.create_index(db, result.extraction_id, job.id, job.payload["profile"], expected, result.vectors)
        audit.record(db, "candidate.indexed", actor_id=job.requested_by_id, vacancy_id=job.vacancy_id,
            application_id=job.application_id, job_id=job.id, worker_id=job.worker_id, attempt=job.attempts)
    return {"extraction_id": result.extraction_id, "status": result.status}


def target(db, actor_id, vacancy_id, configuration_id):
    staff(db, actor_id)
    vacancy = job_store.scoped_vacancy(db, actor_id, vacancy_id)
    if vacancy is None or vacancy.status == "archived":
        raise jobs.JobError(404, "Vacancy not found")
    config = store.configuration(db, vacancy_id, configuration_id)
    if config is None:
        raise jobs.JobError(409, "An approved vacancy configuration is required")
    # Omit salary, identity, assessments and eligibility thresholds from semantic retrieval.
    text = clean("\n".join([config.title, config.seniority, config.jd, config.responsibilities] +
        [criterion.name + ": " + criterion.description for criterion in store.criteria(db, config.id)]))
    # Deterministic bounded query; report truncation instead of silently implying the full JD was used.
    tokens = tokenizer().encode(text, disallowed_special=())
    return tokenizer().decode(tokens[:512]), len(tokens) > 512


def group(rows, per_person, pool):
    grouped = {}
    for chunk, person, application_id, document_id, version, extraction_id, distance in rows:
        if person not in grouped:
            if len(grouped) >= pool:
                continue
            grouped[person] = []
        parts = grouped[person]
        if len(parts) >= per_person or any(p["text"].casefold() == chunk.text.casefold() for p in parts):
            continue
        parts.append({"chunk_id": chunk.id, "fact_id": chunk.fact_id, "text": chunk.text,
            "source_ids": chunk.source_ids, "application_id": application_id, "document_id": document_id,
            "document_version": version, "extraction_id": extraction_id})
    return [{"person": identifier, "evidence": parts} for identifier, parts in grouped.items() if parts]


def retrieve(db, actor_id, vacancy_id, request, *, context=None):
    settings = get_settings()
    query, truncated = target(db, actor_id, vacancy_id, request.configuration_id)
    p = profile(settings)
    embedding = rag_providers.embedding_provider(settings)
    reranker = rag_providers.reranking_provider(settings)
    if not rag_providers.embedding_configured(settings) or embedding is None or reranker is None:
        raise jobs.JobError(503, "Configure local Qwen embeddings and reranker before candidate retrieval")
    if db.bind.dialect.name != "postgresql":
        raise jobs.JobError(503, "Candidate retrieval requires PostgreSQL/pgvector")
    if context is None:
        deadline = time.monotonic() + settings.local_model_timeout_seconds
        def check():
            if time.monotonic() >= deadline:
                raise TimeoutError()
        context = SimpleNamespace(check=check, deadline=deadline, data_sessions=session_scope)
    db.rollback()
    vector = rag_accounting.call_embedding(embedding, [query], p, context, actor_id, input_type="query", purpose="candidate_query")[0]
    current, _ = target(db, actor_id, vacancy_id, request.configuration_id)
    if current != query or profile(get_settings()) != p:
        raise jobs.JobError(409, "Retrieval inputs changed; retry")
    rows = store.search(db, actor_id, p, vector, settings.candidate_retrieval_top_k,
        settings.candidate_min_similarity, vacancy_id, settings.candidate_chunks_per_person)
    candidates = group(rows, settings.candidate_chunks_per_person, settings.candidate_rerank_pool)
    # Check each source again before sending grouped evidence to the local model.
    for candidate in candidates:
        for evidence in candidate["evidence"]:
            binding(db, actor_id, evidence["extraction_id"])
    db.rollback()
    passages = ["\n".join(f"fact {part['fact_id']} sources {part['source_ids']}: {part['text']}" for part in candidate["evidence"])
        for candidate in candidates]
    # Adapter returns order only, not relevance scores; vector threshold gates relevance.
    order = reranker.rank(query, passages, context=context) if passages else []
    if len(order) != len(candidates) or any(type(i) is not int for i in order) or set(order) != set(range(len(candidates))):
        raise ProcessingError("rag_invalid_vectors")
    context.check()
    current, _ = target(db, actor_id, vacancy_id, request.configuration_id)
    if current != query or profile(get_settings()) != p:
        raise jobs.JobError(409, "Retrieval inputs changed; retry")
    valid_ids = {row[0].id for row in store.search(db, actor_id, p, vector, settings.candidate_retrieval_top_k,
        settings.candidate_min_similarity, vacancy_id, settings.candidate_chunks_per_person)}
    # Fail closed rather than returning stale/private evidence if any selected source changed mid-call.
    selected = [candidates[i] for i in order[:min(request.limit, 10)]]
    for candidate in selected:
        for evidence in candidate["evidence"]:
            binding(db, actor_id, evidence["extraction_id"])
            if evidence["chunk_id"] not in valid_ids:
                raise jobs.JobError(409, "Candidate evidence changed during retrieval; retry")
    audit.record(db, "candidate.retrieval_preview", actor_id=actor_id, vacancy_id=vacancy_id,
        configuration_id=request.configuration_id)
    db.commit()
    return {"vacancy_id": vacancy_id, "configuration_id": request.configuration_id,
        "query_truncated": truncated, "min_cosine_similarity": settings.candidate_min_similarity,
        "retrieved_chunks": len(rows), "reranked_candidates": len(candidates), "items": selected}
