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
from app.services import audit, experience, jobs, rag_accounting, rag_providers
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


# The reranker reads one text next to each person's facts, within the local model's 2,048-token window
# and its 4,000-character query limit, so its query stays short.
RERANK_QUERY_TOKENS = 512
RERANK_QUERY_CHARS = 4000
RERANK_PASSAGE_TOKENS = 1100
CRITERION_TOKENS = 256
# Reciprocal rank fusion constant: blends the weighted similarity order with the reranker's order.
FUSION_K = 60


def target(db, actor_id, vacancy_id, configuration_id):
    """The approved configuration a search may use: staff on a live vacancy only."""
    staff(db, actor_id)
    vacancy = job_store.scoped_vacancy(db, actor_id, vacancy_id)
    if vacancy is None or vacancy.status == "archived":
        raise jobs.JobError(404, "Vacancy not found")
    config = store.configuration(db, vacancy_id, configuration_id)
    if config is None:
        raise jobs.JobError(409, "An approved vacancy configuration is required")
    return config


def bounded(text, limit):
    tokens = tokenizer().encode(text, disallowed_special=())
    return tokenizer().decode(tokens[:limit]), len(tokens) > limit


def plan(db, config, settings):
    """What resume facts are compared with: one text for the role and one per scorecard criterion.
    Salary, identity, assessments and eligibility thresholds are left out."""
    criteria = store.criteria(db, config.id)
    title, seniority = config.title or "", config.seniority or ""
    role, truncated = bounded(clean("\n".join([title, seniority, config.jd or "", config.responsibilities or ""])),
        settings.candidate_query_tokens)
    items = [{"index": number, "level": criterion.level, "weight": float(criterion.weight),
        "text": bounded(clean(f"{title}: {criterion.name}: {criterion.description}"), CRITERION_TOKENS)[0]}
        for number, criterion in enumerate(criteria, start=1)]
    # Criteria first so they are never cut off; the description fills what room is left.
    rerank = bounded(clean("\n".join([title, seniority] + [c.name + ": " + c.description for c in criteria]
        + [config.responsibilities or "", config.jd or ""])), RERANK_QUERY_TOKENS)[0][:RERANK_QUERY_CHARS]
    levels = [{key: band[key] for key in ("level", "min_years", "max_years")} for band in config.levels or []]
    return {"texts": [role] + [item["text"] for item in items], "criteria": items, "levels": levels,
        "rerank": rerank, "truncated": truncated}


def professional_facts(db, extraction_id):
    """A resume's professional facts with checked quotes (no DISC or IQ), as matching reads them, and its sources."""
    sources = store.sources(db, extraction_id)
    facts = []
    for fact in store.facts(db, extraction_id):
        refs = []
        for cite in fact.citations:
            source = sources.get(cite.get("source_id"))
            quote = clean(cite.get("quote", ""))
            if source is not None and quote and not re.search(r"\b(?:DISC|IQ)\b", quote, re.I) and cite.get("quote", "") in source.text:
                refs.append({"source_id": source.id, "quote": quote})
        allowed = FIELDS.get(fact.category, ()) + (("start_date", "end_date") if fact.category == "employment" else ())
        fields = {key: fact.fields[key] for key in allowed if fact.fields.get(key)}
        if refs and fields and not re.search(r"\b(?:DISC|IQ)\b", json.dumps(fields), re.I):
            fields = {key: [clean(v) for v in value] if isinstance(value, list) else (str(value) if key in {"start_date", "end_date"} and re.fullmatch(r"\d{4}(?:-\d{2}(?:-\d{2})?)?", str(value)) else clean(str(value)))
                for key, value in fields.items()}
            facts.append({"evidence_id": fact.id, "category": fact.category, "fields": fields, "citations": refs})
    return facts, sources


def place(db, extraction_id, levels):
    """The level a resume is scored at: the band its counted years fall in, as discovery scoring places it."""
    if not levels:
        return None
    facts, _ = professional_facts(db, extraction_id)
    return experience.place(levels, experience.counted_years([f["fields"] for f in facts if f["category"] == "employment"]))


def collect(db, actor_id, p, vectors, settings, vacancy_id):
    """Each query vector's closest facts per person: their best similarity to it and the rows found."""
    found = {}
    for index, vector in enumerate(vectors):
        for row in store.search(db, actor_id, p, vector, settings.candidate_retrieval_top_k,
                settings.candidate_min_similarity, vacancy_id, settings.candidate_chunks_per_person):
            chunk, person, distance = row[0], row[1], row[6]
            entry = found.setdefault(person, {"best": {}, "rows": {}})
            entry["rows"][chunk.id] = row
            similarity = 1 - float(distance)
            if similarity > entry["best"].get(index, (-1.0, None))[0]:
                entry["best"][index] = (similarity, chunk.id)
    return found


def weigh(best, criteria, context_weight):
    """Weighted similarity: each criterion counts by its scorecard weight, the role text by context_weight.
    A vector with no fact above the similarity gate counts as 0."""
    role = best.get(0, (0.0, None))[0]
    total = sum(item["weight"] for item in criteria)
    if not total:
        return role
    part = sum(item["weight"] * best.get(item["index"], (0.0, None))[0] for item in criteria) / total
    return (1 - context_weight) * part + context_weight * role


def evidence(entry, criteria, per_person, primary):
    """Up to per_person facts: the best fact for each criterion (heaviest first) and the role text, then the
    closest of the rest. One always comes from the primary resume, the one discovery scoring reads."""
    rows = entry["rows"]
    weights = {0: 0.0, **{item["index"]: item["weight"] for item in criteria}}
    picked = [chunk_id for _, chunk_id in sorted(((weights[index] * similarity, chunk_id)
        for index, (similarity, chunk_id) in entry["best"].items() if index in weights), key=lambda pair: -pair[0])]
    picked += [row[0].id for row in sorted(rows.values(), key=lambda row: (row[6], row[0].id))]
    chosen, texts = [], set()
    for chunk_id in picked:
        text = rows[chunk_id][0].text.casefold()
        if chunk_id in chosen or text in texts:
            continue
        chosen.append(chunk_id); texts.add(text)
        if len(chosen) == per_person:
            break
    if not any(rows[chunk_id][5] == primary for chunk_id in chosen):
        newest = sorted((row for row in rows.values() if row[5] == primary), key=lambda row: (row[6], row[0].id))
        by_text = {rows[chunk_id][0].text.casefold(): chunk_id for chunk_id in chosen}
        # Prefer the same fact from the newest resume (an older upload often repeats it), else its closest fact.
        same = next((row for row in newest if row[0].text.casefold() in by_text), None)
        if same is not None:
            chosen[chosen.index(by_text[same[0].text.casefold()])] = same[0].id
        else:
            chosen = chosen[:per_person - 1] + [newest[0][0].id]
    return [{"chunk_id": chunk.id, "fact_id": chunk.fact_id, "text": chunk.text, "source_ids": chunk.source_ids,
        "application_id": application_id, "document_id": document_id, "document_version": version,
        "extraction_id": extraction_id}
        for chunk, _, application_id, document_id, version, extraction_id, _ in (rows[chunk_id] for chunk_id in chosen)]


def fuse(count, order):
    """Positions 0..count-1 (best weighted similarity first) re-ordered by reciprocal rank fusion with the reranker."""
    rank = {position: spot for spot, position in enumerate(order)}
    return sorted(range(count), key=lambda i: (-(1 / (FUSION_K + i + 1) + 1 / (FUSION_K + rank[i] + 1)), i))


def shortlist(db, found, search, settings):
    """People ranked by weighted similarity to the criteria of the level they would be scored at."""
    people = []
    for person, entry in found.items():
        # The newest resume among those found is the one discovery scoring reads; its years set the level.
        primary = max(entry["rows"].values(), key=lambda row: (row[3], row[5]))[5]
        level = place(db, primary, search["levels"])
        criteria = [item for item in search["criteria"] if level is None or item["level"] == level]
        score = weigh(entry["best"], criteria, settings.candidate_context_weight)
        if score > 0:
            people.append({"person": person, "score": score,
                "evidence": evidence(entry, criteria, settings.candidate_chunks_per_person, primary)})
    people.sort(key=lambda item: (-item["score"], str(item["person"])))
    return [{"person": item["person"], "evidence": item["evidence"]} for item in people[:settings.candidate_rerank_pool]]


def passage(candidate):
    text = "\n".join(f"fact {part['fact_id']} sources {part['source_ids']}: {part['text']}" for part in candidate["evidence"])
    return bounded(text, RERANK_PASSAGE_TOKENS)[0]


def retrieve(db, actor_id, vacancy_id, request, *, context=None):
    settings = get_settings()
    search = plan(db, target(db, actor_id, vacancy_id, request.configuration_id), settings)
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
    vectors = []
    for start in range(0, len(search["texts"]), 32):
        vectors.extend(rag_accounting.call_embedding(embedding, search["texts"][start:start+32], p, context, actor_id,
            input_type="query", purpose="candidate_query"))
    def unchanged():
        current = plan(db, target(db, actor_id, vacancy_id, request.configuration_id), get_settings())
        if current != search or profile(get_settings()) != p:
            raise jobs.JobError(409, "Retrieval inputs changed; retry")
    unchanged()
    found = collect(db, actor_id, p, vectors, settings, vacancy_id)
    candidates = shortlist(db, found, search, settings)
    # Check each source again before sending grouped evidence to the local model.
    for candidate in candidates:
        for part in candidate["evidence"]:
            binding(db, actor_id, part["extraction_id"])
    db.rollback()
    passages = [passage(candidate) for candidate in candidates]
    # Adapter returns order only, not relevance scores; the similarity gate decides who is relevant.
    order = reranker.rank(search["rerank"], passages, context=context) if passages else []
    if len(order) != len(candidates) or any(type(i) is not int for i in order) or set(order) != set(range(len(candidates))):
        raise ProcessingError("rag_invalid_vectors")
    context.check()
    unchanged()
    valid_ids = {chunk_id for entry in collect(db, actor_id, p, vectors, settings, vacancy_id).values() for chunk_id in entry["rows"]}
    # Fail closed rather than returning stale/private evidence if any selected source changed mid-call.
    selected = [candidates[i] for i in fuse(len(candidates), order)[:min(request.limit, 10)]]
    for candidate in selected:
        for part in candidate["evidence"]:
            binding(db, actor_id, part["extraction_id"])
            if part["chunk_id"] not in valid_ids:
                raise jobs.JobError(409, "Candidate evidence changed during retrieval; retry")
    audit.record(db, "candidate.retrieval_preview", actor_id=actor_id, vacancy_id=vacancy_id,
        configuration_id=request.configuration_id)
    db.commit()
    return {"vacancy_id": vacancy_id, "configuration_id": request.configuration_id,
        "query_truncated": search["truncated"], "min_cosine_similarity": settings.candidate_min_similarity,
        "retrieved_chunks": sum(len(entry["rows"]) for entry in found.values()),
        "reranked_candidates": len(candidates), "items": selected}
