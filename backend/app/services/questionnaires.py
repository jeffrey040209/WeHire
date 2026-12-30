from sqlalchemy.exc import IntegrityError
from app.services import ai_models
from app.crud import questionnaires as _persistence
from app.services import recruitment_pipeline
"""Assigned-staff question generation and explicit assigned-staff immutable publication."""
import json
from app.agents.model_client import configured
from app.core.config import get_settings
from app.core.permissions import STAFF_ROLES
from app.core.datetime_display import display_datetime
from app.crud import jobs as job_store,questionnaires as store,vacancies as vacancy_store
from app.schemas.questionnaire import MandatoryRule,QuestionnaireDraft,QuestionnaireSnapshot,QuestionnaireResult,validate_coverage
from app.schemas.vacancy import RoleBriefInput
from app.services import audit,jobs,vacancies


def source(db,auth,vacancy_id,configuration_id,*,lock=False):
    vacancy=vacancies.scoped(db,vacancy_id,auth.user.id,lock=lock)
    if vacancy.is_external:
        raise jobs.JobError(409, "Mandatory questions do not apply to external vacancies")
    return vacancy,vacancies.get_version(db,vacancy,configuration_id)

def rules(db,configuration_id):
    return [MandatoryRule(rule_id=rule.id,name=rule.name,requirement=rule.requirement) for rule in vacancy_store.rules(db,configuration_id)]

def context(record):
    return RoleBriefInput(**{key:getattr(record,key) for key in vacancies.BRIEF_FIELDS})

def active(db,vacancy,configuration):
    approved=[item for item in vacancy_store.configurations(db,vacancy.id) if item.status=="approved"]
    return bool(vacancy.status=="approved" and configuration.status=="approved" and approved and approved[0].id==configuration.id)

def current(db,job):
    snapshot=QuestionnaireSnapshot.model_validate(job.payload)
    vacancy=job_store.scoped_vacancy(db,job.requested_by_id,job.vacancy_id)
    configuration=vacancy_store.configuration(db,job.vacancy_id,snapshot.configuration_id)
    return bool(vacancy and configuration and active(db,vacancy,configuration)
        and configuration.revision==snapshot.source_revision and context(configuration)==snapshot.role_context
        and [item.model_dump() for item in rules(db,configuration.id)]==[item.model_dump() for item in snapshot.rules])

def draft_for(db,record):
    items=store.items(db,record.id)
    return QuestionnaireDraft(questions=[{"rule_id":item.rule_id,"question":item.question,"combination":item.combination} for item in items if item.kind=="question"],
        review_flags=[{"rule_id":item.rule_id,"reason":item.review_reason} for item in items if item.kind=="review_flag"])

def questionnaire_view(db,record):
    return {"id":record.id,"job_id":record.job_id,"configuration_id":record.configuration_id,
        "source_revision":record.source_revision,"status":record.status,"created_by":record.created_by,
        "stale_at_completion":record.stale_at_completion,"created_at":display_datetime(record.created_at),
        "published_by":record.published_by,"published_at":display_datetime(record.published_at),
        "items":[{"id":item.id,"rule_id":item.rule_id,"kind":item.kind,"question":item.question,"review_reason":item.review_reason,"position":item.position,"combination":item.combination} for item in store.items(db,record.id)]}

def status(db,auth,vacancy_id,configuration_id,job_id):
    source(db,auth,vacancy_id,configuration_id)
    job=job_store.get(db,job_id)
    if job is None or job.vacancy_id!=vacancy_id or job.task_type not in store.TASKS or job.payload.get("configuration_id")!=configuration_id:
        raise jobs.JobError(404,"Questionnaire job not found")
    return {**jobs.status(db,auth,job_id),"stale":not current(db,job)}

def overview(db,auth,vacancy_id,configuration_id):
    vacancy,configuration=source(db,auth,vacancy_id,configuration_id)
    # Read statuses before saved sets to avoid reporting success with pre-completion data.
    history=[status(db,auth,vacancy_id,configuration_id,job.id) for job in store.recent_jobs(db,vacancy_id,configuration_id)]
    publication=store.published(db,configuration_id)
    records=[]
    for record in store.sets(db,configuration_id):
        job=job_store.get(db,record.job_id)
        records.append({**questionnaire_view(db,record),"stale":not current(db,job) if job else True})
    return {"configuration_id":configuration_id,"source_revision":configuration.revision,
        "source_active":active(db,vacancy,configuration),"rules":[item.model_dump() for item in rules(db,configuration_id)],
        "generation_available":configured(get_settings()),"can_publish":bool(auth.roles.intersection(STAFF_ROLES)),
        "published_id":publication.id if publication else None,"questionnaires":records,"jobs":history}

def enqueue(db,auth,vacancy_id,configuration_id,request,key,*,commit=True):
    vacancy,configuration=source(db,auth,vacancy_id,configuration_id,lock=True)
    fingerprint=jobs.digest(json.dumps({"task":"questionnaire","configuration_id":configuration_id,**request.model_dump()},sort_keys=True))
    existing=job_store.by_key(db,auth.user.id,vacancy_id,jobs.digest(key))
    if existing is not None:
        if existing.deleted_at is not None or existing.task_type not in store.TASKS or existing.payload_hash!=fingerprint:
            raise jobs.JobError(409,"Idempotency key is reserved for a different request")
        audit.job_event(db,existing,"job.enqueue_replayed");(db.commit() if commit else db.flush())
        return status(db,auth,vacancy_id,configuration_id,existing.id)
    if commit:recruitment_pipeline.guard_manual(db,configuration_id,stage="questions")
    if not active(db,vacancy,configuration):
        raise jobs.JobError(409,"Select the current active approved configuration")
    if store.published(db,configuration_id):
        raise jobs.JobError(409,"This configuration already has a published questionnaire; it cannot be replaced")
    required=rules(db,configuration_id)
    if not required:raise jobs.JobError(422,"No mandatory rules: a questionnaire is not required")
    settings=ai_models.applied(db, get_settings())
    if not configured(settings):raise jobs.JobError(503,"Configure the server-side Alibaba model and credentials")
    previous=None
    if request.parent_questionnaire_id:
        parent=store.get(db,configuration_id,request.parent_questionnaire_id)
        if parent is None:raise jobs.JobError(404,"Questionnaire not found")
        parent_job=job_store.get(db,parent.job_id)
        if parent.status!="draft" or parent.stale_at_completion or parent_job is None or not current(db,parent_job):
            raise jobs.JobError(409,"Questionnaire is unavailable or stale")
        previous=draft_for(db,parent)
    snapshot=QuestionnaireSnapshot(configuration_id=configuration_id,source_revision=configuration.revision,
        rules=required,role_context=context(configuration),parent_questionnaire_id=request.parent_questionnaire_id,
        instruction=request.instruction,previous_draft=previous,model=settings.llm_model,base_url=settings.llm_base_url,
        temperature=settings.llm_temperature,max_tokens=settings.llm_max_tokens,
        timeout_seconds=settings.scorecard_timeout_seconds,)
    job,created=job_store.insert_once(db,{"requested_by_id":auth.user.id,"vacancy_id":vacancy_id,"application_id":None,
        "task_type":"questionnaire.revise" if previous else "questionnaire.generate","payload":snapshot.model_dump(mode="json"),
        "payload_hash":fingerprint,"idempotency_hash":jobs.digest(key),"max_attempts":settings.job_max_attempts,
        "status":"queued","attempts":0,"available_at":job_store.clock(db)})
    if not created:raise jobs.JobError(409,"Questionnaire changed concurrently; retry the original request")
    audit.job_event(db,job,"job.enqueued");(recruitment_pipeline.on_manual(db,job) if commit else None)
    (db.commit() if commit else db.flush())
    return status(db,auth,vacancy_id,configuration_id,job.id)

def finish(db,job,data):
    snapshot=QuestionnaireSnapshot.model_validate(job.payload)
    result=QuestionnaireResult.model_validate(data)
    if result.questionnaire_id is not None:raise ValueError("Questionnaire identifiers are backend assigned")
    for field in ("configuration_id","source_revision","provider","model"):
        if getattr(snapshot,field)!=getattr(result,field):raise ValueError("Questionnaire provenance mismatch")
    validate_coverage(result.draft,snapshot.rules)
    result.stale_at_completion=not current(db,job) or store.published(db,snapshot.configuration_id) is not None
    record=store.by_job(db,job.id)
    if record is None:record=store.add(db,job,snapshot,result)
    elif draft_for(db,record)!=result.draft:raise ValueError("Conflicting saved questionnaire")
    result.questionnaire_id=record.id
    audit.record(db,"questionnaire.drafted",actor_id=job.requested_by_id,vacancy_id=job.vacancy_id,
        configuration_id=snapshot.configuration_id,job_id=job.id,worker_id=job.worker_id,attempt=job.attempts)
    return result.model_dump(mode="json")

def publish(db,auth,vacancy_id,configuration_id,questionnaire_id,request):
    vacancy,configuration=source(db,auth,vacancy_id,configuration_id,lock=True)
    if request.review_confirmed is not True:raise jobs.JobError(422,"Explicit review confirmation is required")
    if not auth.roles.intersection(STAFF_ROLES):raise jobs.JobError(403,"Assigned HR or hiring-manager approval is required")
    record=store.get(db,configuration_id,questionnaire_id,lock=True)
    if record is None:raise jobs.JobError(404,"Questionnaire not found")
    if record.status=="published":return overview(db,auth,vacancy_id,configuration_id)
    job=job_store.get(db,record.job_id)
    if record.stale_at_completion or job is None or not current(db,job):
        raise jobs.JobError(409,"Questionnaire source is stale; generate from the current approved configuration")
    if store.published(db,configuration_id):raise jobs.JobError(409,"A published questionnaire cannot be replaced")
    validate_coverage(draft_for(db,record),rules(db,configuration_id))
    published_at=job_store.clock(db)
    _persistence.assign_value(record, ('status',), "published");_persistence.assign_value(record, ('published_by',), auth.user.id);_persistence.assign_value(record, ('published_at',), published_at)
    audit.record(db,"questionnaire.published",actor_id=auth.user.id,vacancy_id=vacancy_id,
        configuration_id=configuration_id,job_id=record.job_id)
    recruitment_pipeline.on_publication(db,configuration_id)
    try:db.commit()
    except IntegrityError:
        db.rollback();raise jobs.JobError(409,"Publication changed concurrently; reload the questionnaire") from None
    return overview(db,auth,vacancy_id,configuration_id)
