"""Independent, durable candidate discovery. No applications, outreach or screening writes."""
import json
import re
from decimal import Decimal
from langsmith import tracing_context
from app.agents import candidate_discovery as agent
from app.core.config import get_settings
from app.core.datetime_display import display_datetime
from app.crud import discovery as store, jobs as job_store, vacancies as vacancy_store
from app.schemas.candidate_discovery import CandidatePreviewRequest
from app.schemas.discovery import DiscoveryEvaluationResult, DiscoveryRetrievalResult, FrozenCandidate, MAX_EVALUATION_CANDIDATES
from app.schemas.matching import MatchingSnapshot, MatchingResult
from app.services import assistant_attachments, audit, candidate_discovery as retrieval, experience, jobs, scoring
from app.workflows import discovery_graph
from app.services.document_processing import ProcessingError

TASKS = {"discovery.retrieve", "discovery.evaluate"}
TERMINAL = {"succeeded", "failed", "unavailable"}
CATEGORY_LABELS = {"strong_potential": "Strong potential", "potential_fit": "Potential fit", "limited_fit": "Limited fit"}


def scorecard(db, config):
    criteria = [{"criterion_id": c.id, "name": c.name, "description": c.description, "weight": str(c.weight), "level": c.level,
        "anchors": [{"rating": a.rating, "description": a.description} for a in vacancy_store.anchors(db, c.id)]}
        for c in vacancy_store.criteria(db, config.id)]
    levels = [{k: band[k] for k in ("level", "min_years", "max_years")} for band in config.levels or []]
    return {"configuration_id": config.id, "source_revision": config.revision, "title": config.title,
        "jd": config.jd, "responsibilities": config.responsibilities, "location": config.location,
        "employment_type": config.employment_type, "work_mode": config.work_mode,
        "seniority": config.seniority or "", "min_experience_years": config.min_experience_years, "criteria": criteria,
        **({"levels": levels} if levels else {})}


def target(db, actor_id, vacancy_id, configuration_id):
    retrieval.staff(db, actor_id)
    vacancy = job_store.scoped_vacancy(db, actor_id, vacancy_id)
    if vacancy is None or vacancy.status == "archived": raise jobs.JobError(404, "Vacancy not found")
    config = retrieval.store.configuration(db, vacancy_id, configuration_id)
    if config is None: raise jobs.JobError(409, "An approved configuration is required")
    return config


def owned(db, actor_id, vacancy_id, run_id, *, lock=False):
    """A run any staff member on the vacancy can see; each viewer still sees only the people they may see."""
    row = store.run(db, run_id, lock=lock)
    if row is None or row.vacancy_id != vacancy_id:
        raise jobs.JobError(404, "Discovery run not found")
    target(db, actor_id, vacancy_id, row.configuration_id)
    return row


def config_stale(db, run):
    config = retrieval.store.configuration(db, run.vacancy_id, run.configuration_id)
    return (config is None or store.latest_approved(db, run.vacancy_id) != run.configuration_id
        or scorecard(db, config) != run.snapshot["scorecard"])


def source_stale(db, actor_id, frozen):
    current = retrieval.store.binding(db, actor_id, frozen["extraction_id"])
    return (current is None or current["document_id"] != frozen["document_id"]
        or current["person"] != store.frozen_person(frozen))


def enabled(): return get_settings().candidate_discovery_enabled


def enqueue(db, actor_id, vacancy_id, configuration_id, key, *, commit=True):
    """Start a search when staff ask for one. Approving a vacancy never starts one."""
    if not enabled(): raise jobs.JobError(503, "Candidate discovery is disabled")
    config = target(db, actor_id, vacancy_id, configuration_id)
    job_store.lock_job_vacancy(db, type("Scope", (), {"vacancy_id": vacancy_id})())
    config = target(db, actor_id, vacancy_id, configuration_id)
    if store.latest_approved(db, vacancy_id) != config.id:
        raise jobs.JobError(409, "Select the latest approved configuration for discovery")
    hashed = jobs.digest(key)
    previous = store.by_key(db, config.id, actor_id, hashed)
    if previous is not None:
        if previous.deleted_at is not None: raise jobs.JobError(409, "Request key is archived")
        return {"id": previous.id, "status": previous.status, "replayed": True}
    if store.active(db, config.id) is not None:
        raise jobs.JobError(409, "Discovery is already running for this configuration")
    settings = get_settings()
    frozen = {"scorecard": scorecard(db, config), "provider": "alibaba", "model": settings.llm_model,
        "base_url": settings.llm_base_url, "temperature": settings.llm_temperature,
        "max_tokens": settings.llm_max_tokens, "timeout_seconds": settings.scorecard_timeout_seconds,
        "strong_min": "75.00", "potential_min": "50.00", "candidate_limit": MAX_EVALUATION_CANDIDATES}
    row = store.create_run(db, vacancy_id=vacancy_id, configuration_id=config.id, requested_by_id=actor_id,
        trigger="refresh", request_key=hashed, snapshot=frozen, status="queued", phase="retrieval")
    advance(db, row)
    audit.record(db, "discovery.queued", actor_id=actor_id, vacancy_id=vacancy_id, configuration_id=config.id)
    result = {"id": row.id, "status": row.status, "replayed": False}
    db.commit() if commit else db.flush()
    return result


def dispatch(db, run, task_type, result=None):
    payload = {"run_id": run.id, "result_id": result.id if result else None}
    job, _ = job_store.insert_once(db, {"requested_by_id": run.requested_by_id, "vacancy_id": run.vacancy_id,
        "application_id": None, "task_type": task_type, "payload": payload,
        "payload_hash": jobs.digest(json.dumps(payload, sort_keys=True)),
        "idempotency_hash": jobs.digest(f"{task_type}:{run.id}:{result.id if result else 0}"),
        "max_attempts": get_settings().job_max_attempts, "status": "queued", "attempts": 0,
        "available_at": job_store.clock(db)})
    audit.job_event(db, job, "job.enqueued")
    return job.id


def advance(db, run):
    # Target-vacancy lock serializes completions and refresh; graph nodes only mutate this transaction.
    if run.status in {"ready", "failed"}: return
    rows = store.results(db, run.id)
    def inspect(state):
        route = "retrieve" if run.retrieval_job_id is None else "wait"
        if run.phase == "evaluating":
            route = "evaluate" if any(r.status == "pending" and r.job_id is None for r in rows) else (
                "finish" if all(r.status in TERMINAL for r in rows) else "wait")
        return {"run_id": run.id, "route": route}
    def retrieve_node(state):
        run.retrieval_job_id = dispatch(db, run, "discovery.retrieve")
        run.status = "running"
        return state
    def evaluate_node(state):
        if len(rows) > MAX_EVALUATION_CANDIDATES or len({r.person_key for r in rows}) != len(rows): raise ValueError("Discovery candidate cap")
        for row in rows:
            if row.status == "pending" and row.job_id is None:
                row.job_id = dispatch(db, run, "discovery.evaluate", row)
        return state
    def finish_node(state):
        run.status = "ready"; run.phase = "complete"
        audit.record(db, "discovery.completed", actor_id=run.requested_by_id,
            vacancy_id=run.vacancy_id, configuration_id=run.configuration_id)
        return state
    with tracing_context(enabled=False, parent=False):
        graph = discovery_graph.build({"inspect": inspect, "retrieve": retrieve_node, "evaluate": evaluate_node,
            "finish": finish_node, "wait": lambda state: state})
        graph.invoke({"run_id": run.id, "route": "wait"}, {"recursion_limit": 5, "callbacks": []})
    db.flush()


def freeze_candidate(db, run, person):
    # Grouped retrieval can cite several old applications. Evaluate ONE current authorized resume,
    # choosing the newest document among the returned professional evidence references.
    reference = max(person["evidence"], key=lambda part: (part["document_id"], part["extraction_id"]))
    current = retrieval.binding(db, run.requested_by_id, reference["extraction_id"])
    base = {"candidate_id": current["candidate_id"], "person": person["person"], "application_id": reference["application_id"],
        "document_id": reference["document_id"], "extraction_id": reference["extraction_id"]}
    if current["person"] != base["person"] or any(current[key] != base[key] for key in ("application_id", "document_id")):
        raise jobs.JobError(409, "Discovery source changed")
    sources = retrieval.store.sources(db, base["extraction_id"])
    facts = []
    for fact in retrieval.store.facts(db, base["extraction_id"]):
        refs = []
        for cite in fact.citations:
            source = sources.get(cite.get("source_id"))
            quote = retrieval.clean(cite.get("quote", ""))
            if source is not None and quote and not re.search(r"\b(?:DISC|IQ)\b", quote, re.I) and cite.get("quote", "") in source.text:
                refs.append({"source_id": source.id, "quote": quote})
        allowed = retrieval.FIELDS.get(fact.category, ()) + (("start_date", "end_date") if fact.category == "employment" else ())
        fields = {key: fact.fields[key] for key in allowed if fact.fields.get(key)}
        if refs and fields and not re.search(r"\b(?:DISC|IQ)\b", json.dumps(fields), re.I):
            fields = {key: [retrieval.clean(v) for v in value] if isinstance(value, list) else (str(value) if key in {"start_date", "end_date"} and re.fullmatch(r"\d{4}(?:-\d{2}(?:-\d{2})?)?", str(value)) else retrieval.clean(str(value)))
                for key, value in fields.items()}
            facts.append({"evidence_id": fact.id, "category": fact.category, "fields": fields, "citations": refs})
    if not facts:
        return FrozenCandidate(**base, failure_code="source_unavailable")
    quotes = {}
    for fact in facts:
        for ref in fact["citations"]: quotes.setdefault(ref["source_id"], []).append(ref["quote"])
    segments = [{"source_id": sid, "segment_key": sources[sid].segment_key,
        "location": sources[sid].location, "text": "\n".join(dict.fromkeys(texts))} for sid, texts in quotes.items()]
    config = run.snapshot["scorecard"]
    plan = {"criteria": config["criteria"], "seniority": config["seniority"], "min_experience_years": config["min_experience_years"]}
    if levels := config.get("levels"):
        # Multi-level vacancies: score each candidate against the level their counted years fall in.
        employment = [f["fields"] for f in facts if f["category"] == "employment"]
        years = experience.counted_years(employment)
        level = experience.place(levels, years)
        plan = {"criteria": [c for c in config["criteria"] if c.get("level") == level], "seniority": level,
            "min_experience_years": experience.band(levels, level)["min_years"] or None, "levels": levels,
            "level": level, "level_source": "experience", "experience_years": years,
            "internships": experience.internships(employment)}
    try:
        snapshot = MatchingSnapshot(application_id=base["application_id"], document_id=base["document_id"],
            document_version=current["document_version"], extraction_id=base["extraction_id"],
            configuration_id=run.configuration_id, source_revision=config["source_revision"], **plan, evidence=facts, sources=segments,
            **{key: run.snapshot[key] for key in ("provider", "model", "base_url", "temperature", "max_tokens", "timeout_seconds")})
    except ValueError:
        return FrozenCandidate(**base, failure_code="source_limit")
    return FrozenCandidate(**base, matching=snapshot)


def retrieve_process(context, task):
    if not enabled(): raise ProcessingError("discovery_disabled")
    with context.data_sessions() as db:
        job = job_store.get(db, context.llm_recorder.lease.job_id)
        row = owned(db, job.requested_by_id, job.vacancy_id, task.run_id)
        if config_stale(db, row): raise ProcessingError("draft_inputs_changed")
        result = retrieval.retrieve(db, row.requested_by_id, row.vacancy_id,
            CandidatePreviewRequest(configuration_id=row.configuration_id, limit=MAX_EVALUATION_CANDIDATES), context=context)
        people = result["items"]
        if len(people) > MAX_EVALUATION_CANDIDATES or len({p["person"] for p in people}) != len(people):
            raise ValueError("Discovery candidate cap")
        # Retrieval closes transactions around model calls. Recheck after it commits.
        row = owned(db, job.requested_by_id, job.vacancy_id, task.run_id)
        frozen = [freeze_candidate(db, row, person) for person in people]
    return DiscoveryRetrievalResult(run_id=task.run_id, candidates=frozen).model_dump(mode="json")


def evaluate_process(context, task):
    if not enabled(): raise ProcessingError("discovery_disabled")
    with context.data_sessions() as db:
        job = job_store.get(db, context.llm_recorder.lease.job_id)
        row = owned(db, job.requested_by_id, job.vacancy_id, task.run_id)
        result = store.result(db, task.result_id)
        if result is None or result.run_id != row.id or result.job_id != job.id: raise ValueError("Invalid discovery result")
        frozen = result.snapshot
        if len(store.results(db, row.id)) > MAX_EVALUATION_CANDIDATES: raise ValueError("Discovery candidate cap")
        available = (not config_stale(db, row) and store.authorized_source(db, row.requested_by_id, frozen)
            and not source_stale(db, row.requested_by_id, frozen))
        snapshot = MatchingSnapshot.model_validate(frozen["matching"]) if available and frozen.get("matching") else None
    context.check()
    if snapshot is None:
        return DiscoveryEvaluationResult(run_id=task.run_id, result_id=task.result_id, status="unavailable").model_dump()
    output = agent.evaluate(context, snapshot)
    return DiscoveryEvaluationResult(run_id=task.run_id, result_id=task.result_id,
        status="succeeded", matching=MatchingResult.model_validate(output)).model_dump(mode="json")


def classify(calculation, snapshot):
    if calculation["final_total"] is None: return "potential_fit"
    score = Decimal(calculation["final_total"])
    return "strong_potential" if score >= Decimal(snapshot["strong_min"]) else (
        "potential_fit" if score >= Decimal(snapshot["potential_min"]) else "limited_fit")


def evaluation_data(snapshot, output, run):
    calculation = scoring.calculate(snapshot, output)
    category = classify(calculation, run.snapshot)
    supported = sorted((c for c in calculation["criteria"] if c["rating"] > 0),
        key=lambda c: Decimal(c["points"] or "0"), reverse=True)[:2]
    gaps = [{"criterion_id": c["criterion_id"], "name": c["name"], "explanation": c["explanation"]}
        for c in calculation["criteria"] if c["rating"] <= 1]
    summary = f"**{CATEGORY_LABELS[category]}** · **{calculation['earned_points']}/100 provisional points**."
    if supported:
        summary += " " + " ".join(f"**{c['name']}**: {c['explanation'].replace('**', '')[:350]}" for c in supported)
    return {"calculation": calculation, "summary": summary, "gaps": gaps,
        "citations": [cite for c in calculation["criteria"] for cite in c["citations"]]}


def finish(db, job, data):
    run = owned(db, job.requested_by_id, job.vacancy_id, job.payload["run_id"], lock=True)
    if job.task_type == "discovery.retrieve":
        result = DiscoveryRetrievalResult.model_validate(data)
        if result.run_id != run.id or job.id != run.retrieval_job_id: raise ValueError("Discovery provenance mismatch")
        if config_stale(db, run):
            run.status = "failed"; run.failure_code = "draft_inputs_changed"
        else:
            if store.results(db, run.id): raise ValueError("Discovery retrieval already stored")
            for position, frozen in enumerate(result.candidates):
                available = (frozen.matching is not None and store.authorized_source(db, run.requested_by_id, frozen.model_dump())
                    and not source_stale(db, run.requested_by_id, frozen.model_dump()))
                if available:
                    rebuilt = freeze_candidate(db, run, {"person": frozen.person, "evidence": [{
                        "application_id": frozen.application_id, "document_id": frozen.document_id,
                        "extraction_id": frozen.extraction_id}]})
                    if rebuilt != frozen: raise ValueError("Frozen discovery provenance mismatch")
                store.create_result(db, run_id=run.id, candidate_id=frozen.candidate_id,
                    person_key=store.frozen_person(frozen.model_dump()), position=position,
                    snapshot=frozen.model_dump(mode="json"), status="pending" if available else "unavailable",
                    failure_code=None if available else frozen.failure_code or "source_unavailable")
            run.phase = "evaluating"
    else:
        output = DiscoveryEvaluationResult.model_validate(data)
        result = store.result(db, job.payload["result_id"])
        if output.run_id != run.id or result is None or output.result_id != result.id or result.run_id != run.id or result.job_id != job.id:
            raise ValueError("Discovery evaluation provenance mismatch")
        if result.status != "pending": raise ValueError("Discovery evaluation already stored")
        frozen = result.snapshot
        available = (not config_stale(db, run) and store.authorized_source(db, run.requested_by_id, frozen)
            and not source_stale(db, run.requested_by_id, frozen))
        if not available or output.status == "unavailable":
            result.status = "unavailable"; result.failure_code = "source_unavailable"
        else:
            if output.matching is None: raise ValueError("Missing discovery evaluation")
            snapshot = MatchingSnapshot.model_validate(frozen["matching"])
            calculation = evaluation_data(snapshot, output.matching.output, run)
            result.data = calculation; result.category = classify(calculation["calculation"], run.snapshot)
            result.status = "succeeded"
    db.flush()
    return {"run_id": run.id, "result_id": job.payload.get("result_id")}


def on_job(db, job):
    if job.task_type not in TASKS: return
    run = store.run(db, job.payload["run_id"], lock=True)
    if run is None or run.status in {"ready", "failed"}: return
    if job.status == "failed":
        if job.task_type == "discovery.retrieve":
            run.status = "failed"; run.failure_code = job.failure_code
        else:
            result = store.result(db, job.payload["result_id"])
            if result is not None and result.status == "pending":
                result.status = "unavailable" if job.failure_code in {"scope_revoked", "discovery_disabled"} else "failed"
                result.failure_code = job.failure_code
    db.flush()
    advance(db, run)


def run_view(db, row):
    return {"id": row.id, "configuration_id": row.configuration_id, "trigger": row.trigger,
        "status": row.status, "phase": row.phase, "failure_code": row.failure_code,
        "candidate_limit": row.snapshot.get("candidate_limit", 10),
        "failure_reason": jobs.FAILURE_MESSAGES.get(row.failure_code), "stale": config_stale(db, row),
        "created_at": display_datetime(row.created_at)}


def listing(db, actor_id, vacancy_id, configuration_id, before_id=None):
    target(db, actor_id, vacancy_id, configuration_id)
    rows = store.history(db, configuration_id, before_id=before_id)
    return {"items": [run_view(db, row) for row in rows], "next_before": rows[-1].id if len(rows) == 20 else None}


def person_name(db, row, application):
    """The name staff know the person by: the resume's name for an upload, the account's name for an applicant."""
    if application is not None and application.external_name:
        return application.external_name
    user = job_store.user(db, row.candidate_id) if row.candidate_id else None
    name = " ".join(part for part in (user.first_name, user.last_name) if part) if user is not None else ""
    return name or f"Candidate {row.snapshot['application_id']}"


def matchable(db, actor_id):
    """Vacancies the Candidates page can match people to, with each one's newest run (shared by its staff)."""
    retrieval.staff(db, actor_id)
    items = []
    for row in store.matchable(db, actor_id):
        latest = store.history(db, row["configuration_id"], limit=1)
        items.append({"vacancy_id": row["vacancy_id"], "title": row["title"], "configuration_id": row["configuration_id"],
            "version": row["version"], "external": row["is_external"], "latest_run": run_view(db, latest[0]) if latest else None})
    return {"items": items, "enabled": enabled(), "pool": pool(db, actor_id)}


def pool(db, actor_id):
    """How many people a search can find for this actor now (read and indexed resumes); 0 means none are ready."""
    return retrieval.store.pool_size(db, actor_id, retrieval.profile(get_settings()))


def detail(db, actor_id, vacancy_id, run_id, category=None):
    run = owned(db, actor_id, vacancy_id, run_id)
    run_stale = config_stale(db, run)
    items = []
    for row in store.results(db, run.id):
        if not store.authorized_source(db, actor_id, row.snapshot): continue
        stale = run_stale or source_stale(db, actor_id, row.snapshot)
        frozen = row.snapshot
        snapshot = frozen.get("matching")
        application = store.source_application(db, frozen["application_id"])
        item = {"id": row.id, "candidate_id": row.candidate_id, "person": row.person_key,
            "name": person_name(db, row, application), "uploaded": row.candidate_id is None,
            "application_id": frozen["application_id"],
            "document_id": frozen["document_id"], "extraction_id": frozen["extraction_id"],
            "document_version": snapshot["document_version"] if snapshot else None,
            "status": row.status, "category": row.category, "category_label": CATEGORY_LABELS.get(row.category),
            "stale": stale, "failure_code": row.failure_code,
            "failure_reason": jobs.FAILURE_MESSAGES.get(row.failure_code) or ("Source unavailable or exceeds evaluation limits" if row.failure_code else None),
            "data": row.data, "job_id": row.job_id}
        document = store.source_document(db, frozen["application_id"], frozen["document_id"])
        item["attachments"] = [assistant_attachments.descriptor(application, {
            "type": "attachment", "kind": "resume", "record_id": document.id, "submission_id": None,
            "version": document.version, "filename": document.original_filename, "media_type": document.media_type,
            "size_bytes": document.size_bytes})] if document is not None and application is not None else []
        items.append(item)
    progress = {"total": len(items), "completed": sum(i["status"] in TERMINAL for i in items),
        "succeeded": sum(i["status"] == "succeeded" for i in items),
        "failed": sum(i["status"] == "failed" for i in items), "unavailable": sum(i["status"] == "unavailable" for i in items)}
    if category: items = [item for item in items if item["category"] == category]
    items.sort(key=lambda item: (item["status"] != "succeeded" or item["stale"],
        -Decimal(item["data"]["calculation"]["earned_points"]) if item["data"] else Decimal(0), item["id"]))
    return {**run_view(db, run), "items": items, "progress": progress, "pool": pool(db, actor_id),
        "notice": "Provisional professional-evidence comparison only. Interest, availability and eligibility for this role are unconfirmed."}
