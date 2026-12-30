"""Private recommendation snapshots, deterministic precedence and human decisions."""
import json
from pydantic import ValidationError
from app.services import ai_models
from app.core.config import get_settings
from app.core.datetime_display import display_datetime
from app.agents.model_client import configured
from app.crud import review as store,jobs as job_store,documents as document_store,vacancies as vacancy_store,assistant as assistant_store
from app.crud.application_overview import SCREENING_IN_PROGRESS, is_screening_in_progress
from app.schemas.review import RecommendationSnapshot,RecommendationResult,validate_recommendation,CATEGORIES
from app.schemas.matching import MatchingSnapshot, MatchingRequest
from app.schemas.vacancy import RoleBriefInput
from app.services import documents,evidence,eligibility,matching,jobs,audit,vacancies,quality,recruitment_pipeline


def eligibility_context(db,app_id,user_id):
    view=eligibility.staff(db,app_id,user_id)
    return {k:view[k] for k in ('configuration_id','questionnaire_id','submission_id','requirements_changed','resume_configuration_mismatch','current')}


def technical(db,row):
    files=document_store.versions(db,row.application_id)
    history=matching.store.results(db,row.application_id,row.document_id)
    runs=matching.evidence_store.runs(db,row.document_id)
    source_jobs=evidence.store.recent_jobs(db,row.application_id,row.document_id)+matching.store.recent_jobs(db,row.application_id,row.document_id)
    failed=bool(source_jobs and max(source_jobs,key=lambda j:j.id).status=='failed')
    return failed or not files or files[0].id!=row.document_id or not history or history[0].id!=row.id or not runs or runs[0].id!=row.extraction_id


def snapshot(db,auth,app_id,result_id,quality_feedback=()):
    app=documents.owned(db,app_id,auth.user.id,staff=True)
    row=store.screening(db,result_id)
    if row is None or row.application_id!=app.id:raise jobs.JobError(404,'Screening result not found')
    source=job_store.get(db,row.job_id)
    if source is None or source.status!='succeeded':raise jobs.JobError(409,'Matching is not complete')
    original=MatchingSnapshot.model_validate(source.payload)
    config=vacancy_store.configuration(db,app.vacancy_id,row.configuration_id)
    if config is None or config.status!='approved':raise jobs.JobError(409,'Pinned approved configuration unavailable')
    mandatory=eligibility_context(db,app_id,auth.user.id)
    settings=ai_models.applied(db, get_settings())
    role={k:getattr(config,k) for k in vacancies.BRIEF_FIELDS}
    if original.level:
        # Multi-level vacancies: judge the level this screening was scored against.
        role.update(seniority=original.seniority,min_experience_years=original.min_experience_years)
    return app,row,RecommendationSnapshot(**{**original.model_dump(mode='json'),
        'screening_result_id':row.id,'quality_feedback':list(quality_feedback),'role_context':RoleBriefInput(**role),
        'calculation':row.calculation,'eligibility':mandatory,'eligibility_submission_id':mandatory['submission_id'],
        'model':settings.llm_model,'base_url':settings.llm_base_url,'temperature':settings.llm_temperature,
        'max_tokens':settings.llm_max_tokens,'timeout_seconds':settings.scorecard_timeout_seconds,
        'technical_issue':technical(db,row) or mandatory['resume_configuration_mismatch'] or mandatory['configuration_id']!=row.configuration_id})


def enqueue(db,auth,app_id,request,key,*,commit=True,quality_feedback=()):
    app=documents.owned(db,app_id,auth.user.id,staff=True)
    vacancy=vacancies.scoped(db,app.vacancy_id,auth.user.id,lock=True)
    document_store.application(db,app_id,lock=True)
    fingerprint=jobs.digest(json.dumps({'application_id':app_id,**request.model_dump(),
        **({'quality_feedback':list(quality_feedback)} if quality_feedback else {})},sort_keys=True))
    existing=job_store.by_key(db,auth.user.id,app.vacancy_id,jobs.digest(key))
    if existing is not None:
        if existing.task_type!='resume.recommend' or existing.payload_hash!=fingerprint or existing.deleted_at is not None:raise jobs.JobError(409,'Idempotency key reserved for another request')
        return jobs.status(db,auth,existing.id)
    app,row,data=snapshot(db,auth,app_id,request.screening_result_id,quality_feedback)
    if vacancy.status=='archived':raise jobs.JobError(409,'Archived vacancy is read-only')
    if not data.technical_issue and not configured(get_settings()):raise jobs.JobError(503,'Configure the server-side model and credentials')
    # An active identical snapshot is reused even when callers choose another key.
    for active in store.recent_jobs(db,app_id):
        if active.status in {'queued','running'} and active.payload==data.model_dump(mode='json'):return jobs.status(db,auth,active.id)
    # A staff request joins the resume's screening run, as manual extraction, matching and quality checks do,
    # so its completion advances the run (quality check, then finished) instead of leaving it on an old job.
    if commit:recruitment_pipeline.guard_manual(db,data.configuration_id,data.document_id)
    record,created=job_store.insert_once(db,{'requested_by_id':auth.user.id,'vacancy_id':app.vacancy_id,'application_id':app_id,
        'task_type':'resume.recommend','payload':data.model_dump(mode='json'),'payload_hash':fingerprint,'idempotency_hash':jobs.digest(key),
        'max_attempts':get_settings().job_max_attempts,'status':'queued','attempts':0,'available_at':job_store.clock(db)})
    if not created:raise jobs.JobError(409,'Request changed concurrently')
    audit.job_event(db,record,'job.enqueued')
    if commit:recruitment_pipeline.on_manual(db,record);db.commit()
    else:db.flush()
    return jobs.status(db,auth,record.id)


def finish(db,job,data):
    frozen=RecommendationSnapshot.model_validate(job.payload);result=RecommendationResult.model_validate(data)
    if job.application_id!=frozen.application_id:raise ValueError('Recommendation scope mismatch')
    if frozen.technical_issue:
        if result.output.category!='processing_issue' or result.model_calls!=0:raise ValueError('Technical recommendation must be deterministic')
    else:validate_recommendation(result.output,frozen)
    row=store.by_job(db,job.id)
    if row is None:
        store.add_recommendation(db,job_id=job.id,application_id=job.application_id,screening_result_id=frozen.screening_result_id,
            eligibility_submission_id=frozen.eligibility_submission_id,category=result.output.category,data=result.output.model_dump(mode='json'))
        audit.record(db,'review.recommended',actor_id=job.requested_by_id,vacancy_id=job.vacancy_id,application_id=job.application_id,
            configuration_id=frozen.configuration_id,job_id=job.id,worker_id=job.worker_id,attempt=job.attempts)
    elif row.data!=result.output.model_dump(mode='json'):raise ValueError('Conflicting recommendation')
    return result.model_dump(mode='json')


def outdated(db,row,user_id):
    screening=store.screening(db,row.screening_result_id)
    if screening is None:return True
    source=job_store.get(db,row.job_id)
    if source is None:return True
    return technical(db,screening) or eligibility_context(db,row.application_id,user_id)!=source.payload['eligibility']


def view(db,auth,app_id):
    app=documents.owned(db,app_id,auth.user.id,staff=True)
    records=store.recommendations(db,app_id)
    mandatory=eligibility_context(db,app_id,auth.user.id)
    files=document_store.versions(db,app_id);latest=files[0] if files else None
    results=matching.store.results(db,app_id,latest.id) if latest else []
    current=records[0] if records else None
    technical_issue=not results or technical(db,results[0]) or mandatory['resume_configuration_mismatch']
    # Failed/latest source processing is a technical issue, never a low match.
    if latest:
        source_jobs=evidence.store.recent_jobs(db,app_id,latest.id)+matching.store.recent_jobs(db,app_id,latest.id)
        if source_jobs and max(source_jobs,key=lambda j:j.id).status=='failed':technical_issue=True
    recommendation_jobs=store.recent_jobs(db,app_id)
    if recommendation_jobs and recommendation_jobs[0].status=='failed':technical_issue=True
    stale=bool(current and outdated(db,current,auth.user.id))
    review_context={'processing_issue':bool(technical_issue or stale),'screening_result_id':results[0].id if results else None,'document_id':latest.id if latest else None,
        'document_version':latest.version if latest else None,'eligibility':mandatory}
    level=None;checks=[];counted=None
    if results and (source:=job_store.get(db,results[0].job_id)):
        screened=MatchingSnapshot.model_validate(source.payload)
        level=matching.level_view(screened);checks=screened.resume_checks
        # Each job judged in the field and in the specialisation, with its months: how the years behind the
        # minimum check (field years) and the level (relevant years) were counted.
        if screened.experience_jobs:
            counted={'total_years':screened.experience_years,'relevant_years':screened.relevant_years,
                'field_years':screened.field_years,'jobs':screened.experience_jobs}
        if level:level={**level,'comparisons':comparisons(db,app_id,results[0],screened.level)}
        if level and app.level and app.level!=level['level']:
            level={**level,'pending':app.level}
    validation=quality.latest(db,current.id) if current else None
    # Resume evidence contradicting a candidate's mandatory answer is a requirement check for HR.
    active=latest is not None and is_screening_in_progress(db,app_id,latest.id)
    category=(SCREENING_IN_PROGRESS if active else 'processing_issue' if technical_issue or stale else 'requirement_check'
        if mandatory['current']['state'] in {'unknown','not_met'} or quality.contradicted(validation) else current.category if current else None)
    assisted=assistant_store.decision_actions(db,app_id)
    def rec(row):return {'id':row.id,'job_id':row.job_id,'screening_result_id':row.screening_result_id,'created_at':display_datetime(row.created_at),
        'outdated':outdated(db,row,auth.user.id),**row.data}
    return {'application_id':app_id,'configuration_id':mandatory['configuration_id'],'category':category,'outdated':stale,
        'technical_issue':technical_issue,'review_context':review_context,'eligibility':mandatory,'screening_result_id':results[0].id if results else None,
        'calculation':results[0].calculation if results else None,'level':level,'resume_checks':checks,'experience':counted,'recommendation':rec(current) if current else None,
        'recommendations':[rec(row) for row in records],
        'sources':job_store.get(db,current.job_id).payload['sources'] if current else [],
        'jobs':[jobs.status(db,auth,j.id) for j in recommendation_jobs],
        'quality':quality.describe(validation),
        'quality_jobs':[jobs.status(db,auth,j.id) for j in quality.store.recent_jobs(db,app_id)[:5]],
        'decisions':[{'id':d.id,'outcome':d.outcome,'remark':d.remark,'actor_id':d.actor_id,'recommendation_id':d.recommendation_id,
            'created_at':display_datetime(d.created_at),'inputs_changed':d.request_data.get('review_context')!=review_context,
            'via_assistant':d.id in assisted}
            for d in store.decisions(db,app_id)]}


def decide(db,auth,app_id,payload,key):
    app=documents.owned(db,app_id,auth.user.id,staff=True)
    vacancy=vacancies.scoped(db,app.vacancy_id,auth.user.id,lock=True);document_store.application(db,app_id,lock=True)
    request=payload.model_dump(mode='json');existing=store.receipt(db,app_id,key)
    if existing:
        previous = dict(existing.request_data)
        # Preserve replay compatibility for receipts saved before reason became optional remark.
        if 'reason' in previous and 'remark' not in previous:
            previous['remark'] = previous.pop('reason') or None
        if existing.deleted_at is not None or previous!=request:raise jobs.JobError(409,'Decision key reserved for another request')
        return view(db,auth,app_id)
    if vacancy.status=='archived':raise jobs.JobError(409,'Archived vacancy is read-only')
    current=view(db,auth,app_id)
    if request['review_context']!=current['review_context']:raise jobs.JobError(409,'Screening inputs changed; refresh and confirm again')
    row=store.recommendation(db,payload.recommendation_id) if payload.recommendation_id else None
    if row is not None:
        if row.application_id!=app_id or not current['recommendation'] or current['recommendation']['id']!=row.id or outdated(db,row,auth.user.id):raise jobs.JobError(409,'Review the current recommendation before deciding')
    elif payload.recommendation_id is not None or not current['technical_issue']:raise jobs.JobError(409,'Select the current recommendation')
    request['review_context']=current['review_context']
    store.add_decision(db,application_id=app_id,recommendation_id=row.id if row else None,actor_id=auth.user.id,
        outcome=payload.outcome,remark=payload.remark,idempotency_key=key,request_data=request)
    audit.record(db,'review.decided',actor_id=auth.user.id,vacancy_id=app.vacancy_id,application_id=app_id,configuration_id=current['configuration_id'])
    db.commit();return view(db,auth,app_id)


def comparisons(db,app_id,result,scored):
    """The latest score per other level for the screened resume and extraction: side-by-side comparisons and
    earlier screenings at a level staff moved away from, so every level scored stays visible. A failed
    comparison does not hide an older score at that level."""
    found={}
    for job in matching.store.level_jobs(db,app_id,result.document_id):
        level=job.payload.get('level')
        if not level or job.payload.get('extraction_id')!=result.extraction_id or level==scored:continue
        if job.task_type=='resume.match' and job.status!='succeeded':continue
        if level in found and not (found[level]['status']=='failed' and job.status=='succeeded'):continue
        if job.task_type=='resume.match':
            screened=matching.store.result(db,job.id);calculation=screened.calculation if screened else None
        else:
            stored=job_store.result(db,job.id) if job.status=='succeeded' else None
            calculation=(stored.data or {}).get('calculation') if stored else None
        found[level]={'level':level,'job_id':job.id,'status':job.status,'kind':'screening' if job.task_type=='resume.match' else 'comparison',
            'final_total':calculation.get('final_total') if calculation else None,
            'earned_points':calculation.get('earned_points') if calculation else None,
            **(matching.comparison_progress(db, job) if job.status in {'queued','running'} else {})}
    return list(found.values())


def compare_level(db,auth,app_id,payload,key):
    """Score the screened resume against another level as well, without replacing its result or level, so
    HR can compare the two scores before deciding. Changing the level stays a separate, explicit action."""
    app=documents.owned(db,app_id,auth.user.id,staff=True)
    vacancy=vacancies.scoped(db,app.vacancy_id,auth.user.id,lock=True);document_store.application(db,app_id,lock=True)
    if vacancy.status=='archived':raise jobs.JobError(409,'Archived vacancy is read-only')
    files=document_store.versions(db,app_id);latest=files[0] if files else None
    config=vacancy_store.configuration(db,app.vacancy_id,latest.configuration_id) if latest else None
    if config is None or payload.level not in vacancies.level_names(config.levels):
        raise jobs.JobError(422,'Choose one of the levels this vacancy hires for')
    if payload.level==app.level:raise jobs.JobError(409,'The resume is already scored at this level')
    if is_screening_in_progress(db,app_id,latest.id):
        raise jobs.JobError(409,'Wait for screening to finish before comparing levels')
    runs=matching.evidence_store.runs(db,latest.id)
    if not runs:raise jobs.JobError(409,'Screen the resume before comparing levels')
    audit.record(db,'review.level_compared',actor_id=auth.user.id,vacancy_id=app.vacancy_id,application_id=app_id,configuration_id=config.id)
    matching.enqueue(db,auth,app_id,latest.id,MatchingRequest(extraction_id=runs[0].id),key,compare_level=payload.level)
    return view(db,auth,app_id)


def change_level(db,auth,app_id,payload,key):
    """Staff move an application to another level of its vacancy: it is scored again against that level's
    scorecard, then recommended and checked as usual. The staff choice sticks for later screenings."""
    app=documents.owned(db,app_id,auth.user.id,staff=True)
    vacancy=vacancies.scoped(db,app.vacancy_id,auth.user.id,lock=True);document_store.application(db,app_id,lock=True)
    if vacancy.status=='archived':raise jobs.JobError(409,'Archived vacancy is read-only')
    files=document_store.versions(db,app_id);latest=files[0] if files else None
    config=vacancy_store.configuration(db,app.vacancy_id,latest.configuration_id) if latest else None
    if config is None or payload.level not in vacancies.level_names(config.levels):
        raise jobs.JobError(422,'Choose one of the levels this vacancy hires for')
    if is_screening_in_progress(db,app_id,latest.id):
        raise jobs.JobError(409,'Wait for screening to finish before changing the level')
    runs=matching.evidence_store.runs(db,latest.id)
    if not runs:raise jobs.JobError(409,'Screen the resume before choosing a level')
    matching.store.place(app,payload.level,'staff',app.experience_years)
    audit.record(db,'review.level_changed',actor_id=auth.user.id,vacancy_id=app.vacancy_id,application_id=app_id,configuration_id=config.id)
    # A finished comparison at this level that still matches the resume and scorecard becomes the result as
    # is, so only the recommendation and quality check run; otherwise the resume is scored again.
    comparison=matching.reusable_comparison(db,auth,app_id,latest.id,runs[0].id,payload.level)
    if comparison is None:
        matching.enqueue(db,auth,app_id,latest.id,MatchingRequest(extraction_id=runs[0].id),key)
        return view(db,auth,app_id)
    job,screened,created=matching.reuse_comparison(db,auth,comparison,key)
    if created:
        # A level screened before also gets its recommendation and quality check back when nothing they read
        # changed; whatever is not reused runs next, exactly as after a fresh screening.
        last=job
        reused=reuse_recommendation(db,auth,app_id,comparison,screened,key)
        if reused:
            last=reused[0]
            last=quality.reuse_validation(db,auth,app_id,reused[2],reused[1],key) or last
        # The session does not autoflush: the run must point at this job in the database before it is looked up.
        recruitment_pipeline.on_manual(db,last);db.flush();recruitment_pipeline.on_job(db,last)
    db.commit()
    return view(db,auth,app_id)


REUSE_IGNORED=frozenset({'screening_result_id','level_source'})|matching.PROVIDER_SETTINGS


def reuse_recommendation(db,auth,app_id,source,screened,key):
    """A recommendation made earlier for this application, saved again for the screening result that reused a
    score, with no model call. Only when a snapshot built now matches the one it was written from: same evidence,
    score, level, role brief and mandatory answers; the model that wrote it may differ. Every earlier
    recommendation is tried, newest first, so a failed attempt at this level does not hide an older good one.
    Returns (job, recommendation, earlier recommendation) or None, and then the pipeline writes a new one."""
    if screened is None:return None
    built={}
    for earlier in store.recommendations(db,app_id)[:20]:
        if earlier.category=='processing_issue':continue
        earlier_job=job_store.get(db,earlier.job_id);stored=job_store.result(db,earlier.job_id)
        if earlier_job is None or earlier_job.status!='succeeded' or stored is None:continue
        try:
            before=RecommendationSnapshot.model_validate(earlier_job.payload)
            result=RecommendationResult.model_validate(stored.data)
            feedback=tuple(before.quality_feedback)
            if feedback not in built:built[feedback]=snapshot(db,auth,app_id,screened.id,before.quality_feedback)[2]
            current=built[feedback]
            if current.technical_issue:return None
            if not matching.same_inputs(before.model_dump(mode='json'),current.model_dump(mode='json'),REUSE_IGNORED):continue
            validate_recommendation(result.output,current)
        except jobs.JobError:return None
        except (ValidationError,ValueError):continue
        # The copy names the model that wrote the recommendation, not the one configured now.
        payload={**current.model_dump(mode='json'),**{k:v for k,v in before.model_dump(mode='json').items() if k in matching.PROVIDER_SETTINGS}}
        job=matching.completed_job(db,auth,source,'resume.recommend',payload,
            {'task':'resume.recommend','application_id':app_id,'screening_result_id':screened.id,'reused_recommendation':earlier.id},f'{key}:recommendation')
        job_store.add_result(db,job.id,result.model_dump(mode='json'))
        row=store.add_recommendation(db,job_id=job.id,application_id=app_id,screening_result_id=screened.id,
            eligibility_submission_id=current.eligibility_submission_id,category=result.output.category,data=result.output.model_dump(mode='json'))
        audit.record(db,'review.recommendation_reused',actor_id=auth.user.id,vacancy_id=job.vacancy_id,application_id=app_id,
            configuration_id=current.configuration_id,job_id=job.id)
        return job,row,earlier
    return None


def queue(db,auth,vacancy_id,limit=25,offset=0):
    listing=documents.staff_applications(db,vacancy_id,auth.user.id,limit,offset)
    items=[{**app,**view(db,auth,app['application_id'])} for app in listing['items']]
    return {'items':items,'total':listing['total'],'limit':limit,'offset':offset,'counts':{c:sum(i['category']==c for i in items) for c in (*CATEGORIES, SCREENING_IN_PROGRESS)},
        'unrecommended':sum(i['category'] is None for i in items),'timezone':'Asia/Kuala_Lumpur'}
