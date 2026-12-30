from app.services import ai_models
from app.crud import evidence as _persistence
from app.services import recruitment_pipeline
"""Assigned-staff extraction, immutable sources and fenced, atomic completion."""
import json
import logging
from app.agents import evidence_extraction, experience_relevance, resume_ocr
from app.agents.model_client import ProviderError, configured
from app.core.config import get_settings
from app.core.datetime_display import display_datetime
from app.crud import documents as documents_store, evidence as store, jobs as job_store
from app.schemas.evidence import ExtractionResult, ExtractionSnapshot, RelevanceRole, SourceSegment
from app.services import audit, candidate_discovery, documents, jobs
from app.services.document_processing import ProcessingError, parse_original, render_page

logger = logging.getLogger(__name__)


def relevance_role(config):
    """The role each job is judged against, only when relevant years are used: to place a level or to check
    a minimum years. Other vacancies skip the call."""
    if not (config.levels or config.min_experience_years):
        return None
    return RelevanceRole(title=config.title, jd=config.jd or "", responsibilities=config.responsibilities or "")


def source(db, auth, application_id, document_id, *, lock=False):
    application=documents.owned(db,application_id,auth.user.id,staff=True)
    if lock:
        _persistence.lock_application_vacancy(db, application)
        # Match upload's lock order; versions cannot change during completion.
        documents_store.application(db,application_id,lock=True)
        application=documents.owned(db,application_id,auth.user.id,staff=True)
    document=documents_store.document(db,application_id,document_id)
    if document is None:raise jobs.JobError(404,"Resume not found")
    return application,document


def superseded(db, document):
    latest=documents_store.versions(db,document.application_id)
    return not latest or latest[0].id!=document.id


def enqueue(db, auth, application_id, document_id, key,*,commit=True):
    application,document=source(db,auth,application_id,document_id,lock=True)
    fingerprint=jobs.digest(json.dumps({"task":"resume.extract","document_id":document.id,"document_version":document.version},sort_keys=True))
    existing=job_store.by_key(db,auth.user.id,application.vacancy_id,jobs.digest(key))
    if existing is not None:
        if existing.deleted_at is not None or existing.task_type!="resume.extract" or existing.payload_hash!=fingerprint:
            raise jobs.JobError(409,"Idempotency key is reserved for a different request")
        audit.job_event(db,existing,"job.enqueue_replayed")
        (db.commit() if commit else db.flush())
        return status(db,auth,application_id,document_id,existing.id)
    if commit:recruitment_pipeline.guard_manual(db,document.configuration_id,document_id)
    vacancy,_,enabled=documents.context(db,application)
    if vacancy.status=="archived" or not enabled:
        raise jobs.JobError(409,"An active approved vacancy is required")
    if superseded(db,document):
        raise jobs.JobError(409,"This resume version has been superseded; extract the latest version")
    settings=ai_models.applied(db, get_settings())
    if not configured(settings):raise jobs.JobError(503,"Configure the server-side Alibaba model and credentials")
    config=_persistence.enqueue_config(db, document)
    if config is None or config.status!="approved":raise jobs.JobError(409,"The pinned approved configuration is unavailable")
    snapshot=ExtractionSnapshot(document_id=document.id,document_version=document.version,application_id=application.id,
        configuration_id=document.configuration_id,source_revision=config.revision,file_type=document.file_type,
        model=settings.llm_model,base_url=settings.llm_base_url,
        timeout_seconds=settings.scorecard_timeout_seconds,
        temperature=settings.llm_temperature,max_tokens=settings.llm_max_tokens,
        max_bytes=settings.resume_max_bytes,max_pages=settings.resume_max_pages,
        max_uncompressed=settings.resume_docx_max_uncompressed_bytes,max_chars=settings.resume_text_max_chars,
        parse_timeout=settings.resume_validation_timeout_seconds,vision_enabled=settings.resume_vision_enabled,
        ocr_max_pages=settings.resume_ocr_max_pages,relevance_role=relevance_role(config))
    job,created=job_store.insert_once(db,{"requested_by_id":auth.user.id,"vacancy_id":application.vacancy_id,
        "application_id":application.id,"task_type":"resume.extract","payload":snapshot.model_dump(mode="json"),
        "payload_hash":fingerprint,"idempotency_hash":jobs.digest(key),"max_attempts":settings.job_max_attempts,
        "status":"queued","attempts":0,"available_at":job_store.clock(db)})
    if not created:raise jobs.JobError(409,"Extraction changed concurrently; retry the original request")
    audit.job_event(db,job,"job.enqueued")
    (recruitment_pipeline.on_manual(db,job) if commit else None)
    (db.commit() if commit else db.flush())
    return status(db,auth,application_id,document_id,job.id)


def status(db, auth, application_id, document_id, job_id):
    _,document=source(db,auth,application_id,document_id)
    job=job_store.get(db,job_id)
    if job is None or job.task_type!="resume.extract" or job.application_id!=application_id or job.payload.get("document_id")!=document_id:
        raise jobs.JobError(404,"Extraction job not found")
    return {**jobs.status(db,auth,job_id),"document_id":document_id,"document_version":document.version,"superseded":superseded(db,document)}


def list_jobs(db,auth,application_id,document_id):
    source(db,auth,application_id,document_id)
    return {"items":[status(db,auth,application_id,document_id,j.id) for j in store.recent_jobs(db,application_id,document_id) if j.payload.get("document_id")==document_id]}


def evidence(db,auth,application_id,document_id):
    _,document=source(db,auth,application_id,document_id)
    return {"document_id":document.id,"document_version":document.version,"superseded":superseded(db,document),
        "items":[{"id":run.id,"job_id":run.job_id,"document_version":run.document_version,
            "parser_version":run.parser_version,
            "provider":run.provider,"model":run.model,"superseded_at_completion":run.superseded_at_completion,
            "created_at":display_datetime(run.created_at),
            "sources":[{"id":s.id,"segment_key":s.segment_key,"location":s.location,"page":s.page,"method":s.method,"text":s.text} for s in store.sources(db,run.id)],
            "evidence":[{"id":f.id,"category":f.category,"fields":f.fields,"citations":f.citations} for f in store.facts(db,run.id)]}
            for run in store.runs(db,document_id)]}


def process(context,snapshot):
    # Fetch once in a short transaction, then close it before parsing or provider calls.
    with context.data_sessions() as db:
        document=documents_store.document(db,snapshot.application_id,snapshot.document_id)
        if document is None or document.version!=snapshot.document_version or document.configuration_id!=snapshot.configuration_id:
            raise ProcessingError("document_unavailable")
        data=documents_store.content(db,document.id)
    context.check()
    if data is None:raise ProcessingError("document_unavailable")
    parsed=parse_original(data,{"kind":snapshot.file_type,"max_bytes":snapshot.max_bytes,"max_pages":snapshot.max_pages,
        "max_uncompressed":snapshot.max_uncompressed,"max_chars":snapshot.max_chars},snapshot.parse_timeout)
    context.check()
    if parsed.status=="extraction_failed":raise ProcessingError("parse_failed")
    if parsed.truncated:raise ProcessingError("source_limit")
    segments=list(parsed.segments)
    calls=0
    if parsed.empty_pages:
        if not snapshot.vision_enabled:raise ProcessingError("ocr_unavailable")
        if len(parsed.empty_pages)>snapshot.ocr_max_pages:raise ProcessingError("ocr_page_limit")
        for page in parsed.empty_pages:
            context.check()
            image=render_page(data,snapshot,page)
            context.check()
            text,count=resume_ocr.transcribe(context,snapshot,image,page,calls+1)
            calls+=count
            # Never silently drop an unreadable page in a multi-page resume.
            if not text.readable:raise ProcessingError("unreadable_scan")
            segments.append(SourceSegment(key=f"s{len(segments)+1:06d}",location=f"pdf/page/{page}",page=page,
                method="vision_ocr",text=text.text))
    if not segments:raise ProcessingError("no_source_text")
    if sum(len(s.text)+2 for s in segments)>snapshot.max_chars+2:raise ProcessingError("source_limit")
    extracted,count,identity=evidence_extraction.extract(context,snapshot,segments,first_call=calls+1)
    calls+=count
    context.check()
    relevance=None
    if snapshot.relevance_role is not None and extracted.employment:
        try:
            relevance,used=experience_relevance.judge(context,snapshot,extracted.employment,call_number=calls+1)
            calls+=used
        except ProviderError as error:
            calls+=getattr(error,"calls",1)
            # Not fatal: without a judgment the level and minimum years use total counted years.
            logger.warning("Experience relevance unavailable: document_id=%s code=%s",snapshot.document_id,error.code)
        context.check()
    return ExtractionResult(**snapshot.model_dump(include={"document_id","document_version","application_id","configuration_id",
        "source_revision","parser_version","provider","model"}),
        segments=segments,evidence=extracted,candidate_name=identity.name,candidate_email=identity.email,
        candidate_phone=identity.phone,experience_relevance=relevance,model_calls=calls).model_dump(mode="json")


def finish(db,job,data):
    snapshot=ExtractionSnapshot.model_validate(job.payload)
    result=ExtractionResult.model_validate(data)
    for key in ("document_id","document_version","application_id","configuration_id","source_revision",
                "parser_version","provider","model"):
        if getattr(snapshot,key)!=getattr(result,key):raise ValueError("Extraction provenance mismatch")
    document=documents_store.document(db,job.application_id,snapshot.document_id)
    if document is None or document.version!=snapshot.document_version or document.configuration_id!=snapshot.configuration_id:
        raise ProcessingError("document_unavailable")
    # Verify parser/vision page metadata, not just LLM-assigned references.
    for segment in result.segments:
        if snapshot.file_type=="pdf":
            if segment.page is None or segment.location!=f"pdf/page/{segment.page}" or segment.page>snapshot.max_pages:
                raise ValueError("Invalid PDF source")
        elif segment.page is not None or segment.method!="parser" or not segment.location.startswith("word/"):
            raise ValueError("Invalid DOCX source")
    result.superseded_at_completion=superseded(db,document)
    extraction = store.add(db,job,result)
    label_external(db,job,result)
    # Index the resume for the talent pool: portal applicants and resumes staff uploaded to external vacancies alike.
    if not result.superseded_at_completion and candidate_discovery.indexable(db, job.requested_by_id, extraction.id):
        candidate_discovery.enqueue(db, job.requested_by_id, extraction.id, f"candidate-index:extraction:{extraction.id}")
    audit.record(db,"resume.evidence_saved",actor_id=job.requested_by_id,vacancy_id=job.vacancy_id,
        application_id=job.application_id,configuration_id=snapshot.configuration_id,job_id=job.id,
        worker_id=job.worker_id,attempt=job.attempts)
    return result.model_dump(mode="json")


def label_external(db,job,result):
    """External uploads start labelled with the file name and have no account. Use the name, email and
    contact number the extraction model read from the resume (each checked against its quotation).
    Portal applications keep their account identity, and a superseded resume never relabels."""
    if result.superseded_at_completion:
        return
    application=documents_store.application(db,job.application_id,lock=True)
    if application is None or application.candidate_user_id is not None or not application.external_name:
        return
    found={"external_name":result.candidate_name,"external_email":result.candidate_email,"external_phone":result.candidate_phone}
    changes={k:v for k,v in found.items() if v and getattr(application,k)!=v}
    if changes:
        documents_store.label_external(application,**changes)
        # Sessions run with autoflush off, and indexing the resume next re-reads this row under lock, which
        # would discard an unwritten change: write the name and contact details now.
        db.flush()
        audit.record(db,"external.name_from_resume",actor_id=job.requested_by_id,vacancy_id=job.vacancy_id,
            application_id=application.id,job_id=job.id)


def latest_text(db,document_id):
    runs=store.runs(db,document_id)
    if not runs:return None
    run=runs[0]
    sources=store.sources(db,run.id)
    return {"document_id":document_id,"extracted_text":"\n\n".join(s.text for s in sources),
        "text_status":"extracted","text_truncated":False,"extraction_version":run.parser_version,
        "text_origin":"processed_sources","contains_ocr":any(s.method=="vision_ocr" for s in sources)}
