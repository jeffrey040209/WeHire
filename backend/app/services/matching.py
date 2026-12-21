from app.crud import matching as _persistence
from app.services import recruitment_pipeline
"""Pinned matching inputs, scoped staff access and lease-fenced atomic persistence."""
import json
from types import SimpleNamespace
from app.agents.model_client import configured
from app.core.config import get_settings
from app.core.datetime_display import display_datetime
from app.crud import documents as document_store, evidence as evidence_store, vacancies as vacancy_store, matching as store, jobs as job_store
from app.schemas.matching import MatchingSnapshot, MatchingResult
from app.services import application_context, audit, documents, evidence, experience, jobs, resume_checks, scoring


def relevance(db, extraction_job, configuration):
    """The extraction's per-job relevance ({"job", "relevant", "reason"} in employment order) when it was
    judged against this exact configuration revision; None otherwise, so total years are used."""
    payload = extraction_job.payload or {}
    if payload.get("configuration_id") != configuration.id or payload.get("source_revision") != configuration.revision:
        return None
    stored = job_store.result(db, extraction_job.id)
    return (stored.data or {}).get("experience_relevance") if stored else None


def level_plan(application, configuration, facts, judged=None):
    """Multi-level vacancies score one level: the one staff chose, else the one the candidate's years fall in.
    Those years are relevant years when each job was judged against the vacancy, else total counted years."""
    levels = [{k: band[k] for k in ("level", "min_years", "max_years")} for band in configuration.levels or []]
    employment = [f["fields"] for f in facts if f["category"] == "employment"]
    flags = [item["relevant"] for item in judged] if judged and len(judged) == len(employment) else None
    total, relevant = experience.counted_years(employment), experience.relevant_years(employment, flags)
    shown = {"experience_years": total, "relevant_years": relevant, "experience_jobs": experience.jobs(employment, judged if flags else None)}
    # The vacancy's own minimums, whichever level is scored.
    checks = resume_checks.checks(facts, configuration.min_experience_years, configuration.min_cgpa, relevant=flags)
    if not levels:
        return {"seniority": configuration.seniority or "", "min_experience_years": configuration.min_experience_years,
            "resume_checks": checks, **(shown if flags else {})}
    years = relevant if relevant is not None else total
    chosen = application.level if application.level_source == "staff" and experience.band(levels, application.level) else None
    level = chosen or experience.place(levels, years)
    return {"levels": levels, "level": level, "level_source": "staff" if chosen else "experience", **shown,
        "internships": experience.internships(employment), "seniority": level, "min_experience_years": experience.band(levels, level)["min_years"] or None,
        "resume_checks": checks}


def inputs(db,auth,application_id,document_id,extraction_id,*,lock=False):
    application,document=evidence.source(db,auth,application_id,document_id,lock=lock)
    try:configuration=application_context.pinned(db,application)
    except application_context.ContextError as error:raise jobs.JobError(error.status,error.detail) from None
    if configuration is None or configuration.status!="approved" or configuration.id!=document.configuration_id:
        raise jobs.JobError(409,"Resume must match the application's pinned approved configuration")
    extraction=_persistence.extraction_for_document(db, extraction_id, document_id, document)
    if extraction is None:raise jobs.JobError(404,"Evidence extraction not found for this resume version")
    extraction_job=job_store.get(db,extraction.job_id)
    if extraction_job is None or extraction_job.status!="succeeded":
        raise jobs.JobError(409,"Select a successfully completed evidence extraction")
    facts=[{"evidence_id":f.id,"category":f.category,"fields":f.fields,"citations":f.citations}
        for f in evidence_store.facts(db,extraction.id)]
    plan=level_plan(application,configuration,facts,relevance(db,extraction_job,configuration))
    criteria=[{"criterion_id":c.id,"name":c.name,"description":c.description,"weight":str(c.weight),"level":c.level,
        "anchors":[{"rating":a.rating,"description":a.description} for a in vacancy_store.anchors(db,c.id)]}
        for c in vacancy_store.criteria(db,configuration.id) if c.level==plan.get("level","")]
    sources=[{"source_id":s.id,"segment_key":s.segment_key,"location":s.location,"text":s.text}
        for s in evidence_store.sources(db,extraction.id)]
    return application,document,configuration,{"criteria":criteria,"evidence":facts,"sources":sources,**plan}


def superseded(db,snapshot):
    runs=evidence_store.runs(db,snapshot.document_id)
    # Source records are immutable. Newer resume/extraction records mark history, never replace it.
    versions=document_store.versions(db,snapshot.application_id)
    return not versions or versions[0].id!=snapshot.document_id or not runs or runs[0].id!=snapshot.extraction_id


def enqueue(db,auth,application_id,document_id,request,key,*,commit=True,quality_feedback=()):
    application,document=evidence.source(db,auth,application_id,document_id,lock=True)
    fingerprint=jobs.digest(json.dumps({"task":"resume.match","document_id":document_id,"extraction_id":request.extraction_id,
        **({"quality_feedback":list(quality_feedback)} if quality_feedback else {})},sort_keys=True))
    existing=job_store.by_key(db,auth.user.id,application.vacancy_id,jobs.digest(key))
    if existing is not None:
        if existing.deleted_at is not None or existing.task_type!="resume.match" or existing.payload_hash!=fingerprint:
            raise jobs.JobError(409,"Idempotency key is reserved for a different request")
        audit.job_event(db,existing,"job.enqueue_replayed");(db.commit() if commit else db.flush())
        return status(db,auth,application_id,document_id,existing.id)
    if commit:recruitment_pipeline.guard_manual(db,document.configuration_id,document_id)
    application,document,config,data=inputs(db,auth,application_id,document_id,request.extraction_id)
    vacancy,_,enabled=documents.context(db,application)
    if vacancy.status=="archived" or not enabled:raise jobs.JobError(409,"An active approved vacancy is required")
    if evidence.superseded(db,document):raise jobs.JobError(409,"Select the latest resume version for new matching")
    settings=get_settings()
    if not configured(settings):raise jobs.JobError(503,"Configure the server-side Alibaba model and credentials")
    try:
        snapshot=MatchingSnapshot(application_id=application_id,document_id=document_id,document_version=document.version,
            extraction_id=request.extraction_id,configuration_id=config.id,source_revision=config.revision,**data,
            quality_feedback=list(quality_feedback),
            model=settings.llm_model,base_url=settings.llm_base_url,temperature=settings.llm_temperature,
            max_tokens=settings.llm_max_tokens,timeout_seconds=settings.scorecard_timeout_seconds,)
    except ValueError:raise jobs.JobError(409,"The pinned scorecard or evidence is incomplete or exceeds matching limits") from None
    job,created=job_store.insert_once(db,{"requested_by_id":auth.user.id,"vacancy_id":application.vacancy_id,
        "application_id":application_id,"task_type":"resume.match","payload":snapshot.model_dump(mode="json"),
        "payload_hash":fingerprint,"idempotency_hash":jobs.digest(key),"max_attempts":settings.job_max_attempts,
        "status":"queued","attempts":0,"available_at":job_store.clock(db)})
    if not created:raise jobs.JobError(409,"Matching changed concurrently; retry the original request")
    if snapshot.level:
        # Remember the level this application is scored against, for lists, filters and staff changes.
        # The years that placed the level: relevant years when judged, else total counted years.
        years=snapshot.relevant_years if snapshot.relevant_years is not None else snapshot.experience_years
        _persistence.place(application,snapshot.level,snapshot.level_source,years)
    audit.job_event(db,job,"job.enqueued");(recruitment_pipeline.on_manual(db,job) if commit else None)
    (db.commit() if commit else db.flush())
    return status(db,auth,application_id,document_id,job.id)


def status(db,auth,application_id,document_id,job_id):
    evidence.source(db,auth,application_id,document_id)
    job=job_store.get(db,job_id)
    if job is None or job.task_type!="resume.match" or job.application_id!=application_id or job.payload.get("document_id")!=document_id:
        raise jobs.JobError(404,"Matching job not found")
    snapshot=MatchingSnapshot.model_validate(job.payload)
    row=store.result(db,job.id)
    return {**jobs.status(db,auth,job.id),"superseded":superseded(db,snapshot),
        "screening_result":view(db,row,snapshot) if row else None}


def view(db,row,snapshot):
    return {"id":row.id,"job_id":row.job_id,"configuration_id":row.configuration_id,"document_id":row.document_id,
        "document_version":row.document_version,"extraction_id":row.extraction_id,"created_at":display_datetime(row.created_at),
        "provider":snapshot.provider,"model":snapshot.model,"superseded_at_completion":row.superseded_at_completion,
        "superseded":superseded(db,snapshot),"sources":[s.model_dump() for s in snapshot.sources],
        "level":level_view(snapshot),**row.calculation}


def level_view(snapshot):
    """Which level a multi-level screening was scored against, and why; None for one level."""
    if not snapshot.level:
        return None
    band=experience.band(snapshot.levels,snapshot.level) or {}
    return {"level":snapshot.level,"source":snapshot.level_source,"experience_years":snapshot.experience_years,
        "relevant_years":snapshot.relevant_years,"internships":snapshot.internships,
        "range":experience.range_text(band) if band else "","levels":[item["level"] for item in snapshot.levels]}


def history(db,auth,application_id,document_id):
    evidence.source(db,auth,application_id,document_id)
    history=[status(db,auth,application_id,document_id,j.id) for j in store.recent_jobs(db,application_id,document_id)]
    rows=store.results(db,application_id,document_id)
    return {"jobs":history,
        "items":[view(db,r,MatchingSnapshot.model_validate(job_store.get(db,r.job_id).payload)) for r in rows]}


def finish(db,job,data):
    snapshot=MatchingSnapshot.model_validate(job.payload)
    result=MatchingResult.model_validate(data)
    # Recheck exact scoped provenance under vacancy/application/job locks before saving.
    auth=SimpleNamespace(user=job_store.user(db,job.requested_by_id))
    application,document,config,current=inputs(db,auth,snapshot.application_id,snapshot.document_id,snapshot.extraction_id)
    if job.application_id!=snapshot.application_id or job.vacancy_id!=application.vacancy_id or document.version!=snapshot.document_version or config.id!=snapshot.configuration_id or config.revision!=snapshot.source_revision:
        raise ValueError("Matching provenance mismatch")
    # Counted years and internship months use today's date for "Present", so only the level they chose must still match.
    for key in ("experience_years","relevant_years","experience_jobs","internships","resume_checks"):current.pop(key,None)
    rebuilt=MatchingSnapshot.model_validate({**snapshot.model_dump(mode="json"),**current})
    if rebuilt!=snapshot:raise ValueError("Matching inputs changed")
    calculation=scoring.calculate(snapshot,result.output)
    existing=store.result(db,job.id)
    if existing is None:store.add(db,job,snapshot,calculation,superseded(db,snapshot))
    elif existing.calculation!=calculation:raise ValueError("Conflicting matching result")
    audit.record(db,"resume.matching_saved",actor_id=job.requested_by_id,vacancy_id=job.vacancy_id,
        application_id=job.application_id,configuration_id=snapshot.configuration_id,job_id=job.id,worker_id=job.worker_id,attempt=job.attempts)
    return result.model_dump(mode="json")
