from app.services import ai_models
from app.crud import matching as _persistence
from app.services import recruitment_pipeline
"""Pinned matching inputs, scoped staff access and lease-fenced atomic persistence."""
import json
from types import SimpleNamespace
from app.agents.model_client import configured
from app.core.config import get_settings
from app.core.datetime_display import display_datetime
from app.core.security import aware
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


def level_plan(application, configuration, facts, judged=None, level=None):
    """Multi-level vacancies score one level: the one staff chose, else the one the candidate's years fall in.
    Those years are relevant (specialisation) years when each job was judged against the vacancy, else total
    counted years. The minimum-years check uses field (discipline) years instead, so a developer with little
    specialist work still meets "1 year of experience" while being scored at the level their specialist work fits.
    level forces another level for a side-by-side comparison; it never changes the application."""
    levels = [{k: band[k] for k in ("level", "min_years", "max_years")} for band in configuration.levels or []]
    employment = [f["fields"] for f in facts if f["category"] == "employment"]
    flags = [item["relevant"] for item in judged] if judged and len(judged) == len(employment) else None
    # Judgments made before the field question have no in_field: no field years then (shown as unknown rather
    # than guessed), and the minimum is checked against relevant years as it was before.
    field = [bool(item["in_field"] or item["relevant"]) for item in judged] if flags and all("in_field" in item for item in judged) else None
    total, relevant = experience.counted_years(employment), experience.relevant_years(employment, flags)
    shown = {"experience_years": total, "relevant_years": relevant, "field_years": experience.field_years(employment, field),
        "experience_jobs": experience.jobs(employment, judged if flags else None)}
    # The vacancy's own minimums, whichever level is scored, against the years in the role's field.
    checks = resume_checks.checks(facts, configuration.min_experience_years, configuration.min_cgpa,
        in_field=field if field is not None else flags)
    if not levels:
        return {"seniority": configuration.seniority or "", "min_experience_years": configuration.min_experience_years,
            "resume_checks": checks, **(shown if flags else {})}
    years = relevant if relevant is not None else total
    chosen = level if level and experience.band(levels, level) else (
        application.level if application.level_source == "staff" and experience.band(levels, application.level) else None)
    level = chosen or experience.place(levels, years)
    return {"levels": levels, "level": level, "level_source": "staff" if chosen else "experience", **shown,
        "internships": experience.internships(employment), "seniority": level, "min_experience_years": experience.band(levels, level)["min_years"] or None,
        "resume_checks": checks}


def inputs(db,auth,application_id,document_id,extraction_id,*,lock=False,level=None):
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
    plan=level_plan(application,configuration,facts,relevance(db,extraction_job,configuration),level)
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


def enqueue(db,auth,application_id,document_id,request,key,*,commit=True,quality_feedback=(),compare_level=None):
    """Queue matching. compare_level scores the resume against another level of a multi-level vacancy as a
    side-by-side comparison (task resume.compare): its score is kept on the job only, never replaces the
    screening result, never moves the application's level and starts no recommendation."""
    task="resume.compare" if compare_level else "resume.match"
    application,document=evidence.source(db,auth,application_id,document_id,lock=True)
    fingerprint=jobs.digest(json.dumps({"task":task,"document_id":document_id,"extraction_id":request.extraction_id,
        **({"level":compare_level} if compare_level else {}),
        **({"quality_feedback":list(quality_feedback)} if quality_feedback else {})},sort_keys=True))
    existing=job_store.by_key(db,auth.user.id,application.vacancy_id,jobs.digest(key))
    if existing is not None:
        if existing.deleted_at is not None or existing.task_type!=task or existing.payload_hash!=fingerprint:
            raise jobs.JobError(409,"Idempotency key is reserved for a different request")
        audit.job_event(db,existing,"job.enqueue_replayed");(db.commit() if commit else db.flush())
        return jobs.status(db,auth,existing.id) if compare_level else status(db,auth,application_id,document_id,existing.id)
    if commit and not compare_level:recruitment_pipeline.guard_manual(db,document.configuration_id,document_id)
    application,document,config,data=inputs(db,auth,application_id,document_id,request.extraction_id,level=compare_level)
    if compare_level and data.get("level")!=compare_level:raise jobs.JobError(422,"Choose one of the levels this vacancy hires for")
    vacancy,_,enabled=documents.context(db,application)
    if vacancy.status=="archived" or not enabled:raise jobs.JobError(409,"An active approved vacancy is required")
    if evidence.superseded(db,document):raise jobs.JobError(409,"Select the latest resume version for new matching")
    settings=ai_models.applied(db, get_settings())
    if not configured(settings):raise jobs.JobError(503,"Configure the server-side Alibaba model and credentials")
    try:
        snapshot=MatchingSnapshot(application_id=application_id,document_id=document_id,document_version=document.version,
            extraction_id=request.extraction_id,configuration_id=config.id,source_revision=config.revision,**data,
            quality_feedback=list(quality_feedback),
            model=settings.llm_model,base_url=settings.llm_base_url,temperature=settings.llm_temperature,
            max_tokens=settings.llm_max_tokens,timeout_seconds=settings.scorecard_timeout_seconds,)
    except ValueError:raise jobs.JobError(409,"The pinned scorecard or evidence is incomplete or exceeds matching limits") from None
    job,created=job_store.insert_once(db,{"requested_by_id":auth.user.id,"vacancy_id":application.vacancy_id,
        "application_id":application_id,"task_type":task,"payload":snapshot.model_dump(mode="json"),
        "payload_hash":fingerprint,"idempotency_hash":jobs.digest(key),"max_attempts":settings.job_max_attempts,
        "status":"queued","attempts":0,"available_at":job_store.clock(db)})
    if not created:raise jobs.JobError(409,"Matching changed concurrently; retry the original request")
    if snapshot.level and not compare_level:
        # Remember the level this application is scored against, for lists, filters and staff changes.
        # The years that placed the level: relevant years when judged, else total counted years.
        years=snapshot.relevant_years if snapshot.relevant_years is not None else snapshot.experience_years
        _persistence.place(application,snapshot.level,snapshot.level_source,years)
    audit.job_event(db,job,"job.enqueued");(recruitment_pipeline.on_manual(db,job) if commit and not compare_level else None)
    (db.commit() if commit else db.flush())
    return jobs.status(db,auth,job.id) if compare_level else status(db,auth,application_id,document_id,job.id)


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
    ranges = {item["level"]: experience.range_text(item) for item in snapshot.levels}
    return {"level":snapshot.level,"source":snapshot.level_source,"experience_years":snapshot.experience_years,
        "relevant_years":snapshot.relevant_years,"field_years":snapshot.field_years,"internships":snapshot.internships,"compare":comparable(snapshot),
        "range":ranges.get(snapshot.level, ""),"levels":list(ranges),"ranges":ranges}


# Candidates within this many years of a level boundary are offered a comparison with the level across it.
NEAR_BOUNDARY_YEARS = 1.0


def comparable(snapshot):
    """Neighbouring levels whose boundary lies within NEAR_BOUNDARY_YEARS of the candidate's years (relevant
    years when judged, else total), so HR can see the score on both sides; [] without dated jobs."""
    years=snapshot.relevant_years if snapshot.relevant_years is not None else snapshot.experience_years
    names=[item["level"] for item in snapshot.levels]
    if years is None or snapshot.level not in names:
        return []
    here=names.index(snapshot.level);found=[]
    for there in (here-1,here+1):
        if 0<=there<len(names):
            boundary=snapshot.levels[max(here,there)]["min_years"]
            if abs(years-boundary)<=NEAR_BOUNDARY_YEARS:found.append(names[there])
    return found


def comparison_progress(db, job):
    """Expose the comparison's progress using the same timestamps as regular screening."""
    return {"started_at": aware(job.created_at).isoformat(), "steps": [jobs.progress_step(db, job)]}


def reusable_comparison(db,auth,application_id,document_id,extraction_id,level):
    """The latest finished score at this level, from a comparison or an earlier screening, that still matches
    today's inputs exactly: the same resume version, extraction, scorecard revision, criteria and evidence.
    None means score again."""
    for job in store.level_jobs(db,application_id,document_id):
        if job.payload.get("level")!=level or job.status!="succeeded" or job.payload.get("extraction_id")!=extraction_id:
            continue
        stored=job_store.result(db,job.id)
        if stored is None or not isinstance(stored.data,dict) or "output" not in stored.data:
            return None
        snapshot=MatchingSnapshot.model_validate(job.payload)
        try:_,document,config,current=inputs(db,auth,application_id,document_id,extraction_id,level=level)
        except jobs.JobError:return None
        if document.version!=snapshot.document_version or config.id!=snapshot.configuration_id or config.revision!=snapshot.source_revision:
            return None
        # As in finish(): counted years and months move with today's date; only what decides the score must match.
        # How the level was chosen (by experience or by staff) does not change the criteria or the evidence either,
        # so an earlier screening placed by experience is reused when staff move back to its level.
        for key in ("experience_years","relevant_years","field_years","experience_jobs","internships","resume_checks","level_source"):current.pop(key,None)
        if MatchingSnapshot.model_validate({**snapshot.model_dump(mode="json"),**current})!=snapshot:
            return None
        return job
    return None


def reuse_comparison(db,auth,comparison,key):
    """Make a finished score at another level the application's screening result with no further model call: a
    completed resume.match job carrying that score's snapshot and output, and its screening result. The caller
    continues the pipeline from it. Returns (job, screening result, created); a replay with the same key returns
    the earlier job with created False and must start nothing again."""
    # Reached only through a staff level change, so the saved result records the level as chosen by staff.
    snapshot=MatchingSnapshot.model_validate({**comparison.payload,"level_source":"staff"})
    stored=job_store.result(db,comparison.id)
    result=MatchingResult.model_validate({k:stored.data[k] for k in ("output","model_calls")})
    fingerprint={"task":"resume.match","document_id":snapshot.document_id,"extraction_id":snapshot.extraction_id,"reused_comparison":comparison.id}
    existing=job_store.by_key(db,auth.user.id,comparison.vacancy_id,jobs.digest(key))
    if existing is not None:
        if existing.deleted_at is not None or existing.task_type!="resume.match" or existing.payload_hash!=jobs.digest(json.dumps(fingerprint,sort_keys=True)):
            raise jobs.JobError(409,"Idempotency key is reserved for a different request")
        audit.job_event(db,existing,"job.enqueue_replayed")
        return existing,store.result(db,existing.id),False
    recruitment_pipeline.guard_manual(db,snapshot.configuration_id,snapshot.document_id)
    job=completed_job(db,auth,comparison,"resume.match",snapshot.model_dump(mode="json"),fingerprint,key)
    job_store.add_result(db,job.id,result.model_dump(mode="json"))
    screened=store.add(db,job,snapshot,scoring.calculate(snapshot,result.output),superseded(db,snapshot))
    audit.record(db,"resume.comparison_reused",actor_id=auth.user.id,vacancy_id=job.vacancy_id,
        application_id=job.application_id,configuration_id=snapshot.configuration_id,job_id=job.id)
    return job,screened,True


def completed_job(db,auth,source,task_type,payload,fingerprint,key):
    """A job recorded as already succeeded, for work reused from an earlier job instead of run again."""
    current=job_store.clock(db)
    job,created=job_store.insert_once(db,{"requested_by_id":auth.user.id,"vacancy_id":source.vacancy_id,
        "application_id":source.application_id,"task_type":task_type,"payload":payload,
        "payload_hash":jobs.digest(json.dumps(fingerprint,sort_keys=True)),"idempotency_hash":jobs.digest(key),
        "max_attempts":get_settings().job_max_attempts,"status":"succeeded","attempts":0,
        "available_at":current,"started_at":current,"completed_at":current})
    if not created:raise jobs.JobError(409,"Request changed concurrently; retry the original request")
    return job


# Which provider and model wrote a result is a record of who wrote it, not an input it read: switching models does
# not make an earlier result for the same evidence and scorecard wrong. Reuse ignores these; the saved copy keeps them.
PROVIDER_SETTINGS=frozenset({"provider","model","base_url","temperature"})


def same_inputs(before,after,ignored):
    """Two job snapshots match apart from the keys that only identify the records they belong to."""
    strip=lambda data:{k:v for k,v in data.items() if k not in ignored}
    return strip(before)==strip(after)


def finish_comparison(db,job,data):
    """A side-by-side score against another level: computed and kept on the job only."""
    snapshot=MatchingSnapshot.model_validate(job.payload)
    result=MatchingResult.model_validate(data)
    calculation=scoring.calculate(snapshot,result.output)
    audit.record(db,"resume.comparison_saved",actor_id=job.requested_by_id,vacancy_id=job.vacancy_id,
        application_id=job.application_id,configuration_id=snapshot.configuration_id,job_id=job.id,worker_id=job.worker_id,attempt=job.attempts)
    return {**result.model_dump(mode="json"),"calculation":calculation}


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
    for key in ("experience_years","relevant_years","field_years","experience_jobs","internships","resume_checks"):current.pop(key,None)
    rebuilt=MatchingSnapshot.model_validate({**snapshot.model_dump(mode="json"),**current})
    if rebuilt!=snapshot:raise ValueError("Matching inputs changed")
    calculation=scoring.calculate(snapshot,result.output)
    existing=store.result(db,job.id)
    if existing is None:store.add(db,job,snapshot,calculation,superseded(db,snapshot))
    elif existing.calculation!=calculation:raise ValueError("Conflicting matching result")
    audit.record(db,"resume.matching_saved",actor_id=job.requested_by_id,vacancy_id=job.vacancy_id,
        application_id=job.application_id,configuration_id=snapshot.configuration_id,job_id=job.id,worker_id=job.worker_id,attempt=job.attempts)
    return result.model_dump(mode="json")
