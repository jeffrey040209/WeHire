"""Required assessment uploads and independent interpretation lifecycle."""
from app.core.config import get_settings
from app.core.datetime_display import display_datetime
from app.core.security import role_names
from app.crud import assessments as store, documents as document_store, jobs as job_store, administration
from app.models import Application
from app.schemas.assessment import AssessmentSnapshot, AssessmentResult, PROVIDERS
from app.crud import assessment_links as link_store
from app.services import documents, jobs, audit, application_context, application_completion, application_policy
from app.services.assessment_images import preview
from app.agents.assessment_common import validate_report
from app.agents import disc_interpretation, iq_interpretation
from app.services import recruitment_pipeline, disc_questionnaire
from app.crud import disc as disc_store, iq as iq_store
from app.services import iq_test
from app.services.document_processing import ProcessingError


def scope(db,app_id,user_id,*,staff=False,admin=False):
    if admin:
        app=administration.record_by_id(db,True,app_id,Application)
        if app is None:raise documents.DocumentError(404,'Application not found')
        return app
    return documents.owned(db,app_id,user_id,staff=staff)


def listing(db,app_id,user_id,*,staff=False,admin=False):
    scope(db,app_id,user_id,staff=staff,admin=admin)
    items=[]
    for submission in store.submissions(db,app_id):
        history=store.jobs(db,submission.id);job=history[0] if history else None
        extracted=store.extracted(db,job.id) if job else None
        item={'report_status':extracted.data.get('status') if extracted else None,'id':submission.id,'kind':submission.kind,'version':submission.version,'provider':submission.provider,
            'created_at':display_datetime(submission.created_at),'job_id':job.id if job else None,
            'status':job.status if job else 'awaiting_staff','failure_reason':jobs.FAILURE_MESSAGES.get(job.failure_code) if job else 'An assigned staff account is required for automatic interpretation.',
            'images':[{'id':image.id,'position':image.position,'original_filename':image.original_filename,'media_type':image.media_type,'size_bytes':image.size_bytes} for image in store.images(db,submission.id)]}
        if staff or admin:
            extracted=store.extracted(db,job.id) if job else None;explanation=store.explanation(db,job.id) if job else None
            item.update(extracted=extracted.data if extracted else None,explanation=explanation.data if explanation else None,
                interpretation_history=[{'job_id':old.id,'status':old.status,
                    'explanation':previous.data if (previous:=store.explanation(db,old.id)) else None} for old in history])
        items.append(item)
    return {'builtin_disc':disc_questionnaire.describe(db,disc_store.submission(db,app_id)), 'builtin_iq':iq_test.describe(iq_store.submission(db,app_id),staff=staff or admin), 'items':items,'links':links(db),'max_images':3,'max_image_bytes':5*1024*1024,'required':True,'completion':application_completion.status(db,app_id)}


def enqueue(db,application,submission,user_id,key):
    config=application_context.pinned(db,application)
    if config is None or config.id!=submission.configuration_id:raise jobs.JobError(409,'Pinned application context unavailable')
    active=next((job for job in store.jobs(db,submission.id) if job.status in {'queued','running'}),None)
    if active:return active
    settings=get_settings()
    snapshot=AssessmentSnapshot(submission_id=submission.id,application_id=application.id,configuration_id=config.id,
        source_revision=config.revision,kind=submission.kind,image_ids=[image.id for image in store.images(db,submission.id)],
        model=settings.llm_model,base_url=settings.llm_base_url,timeout_seconds=settings.scorecard_timeout_seconds,
        max_tokens=settings.llm_max_tokens,temperature=settings.llm_temperature,)
    job,created=job_store.insert_once(db,dict(requested_by_id=user_id,vacancy_id=application.vacancy_id,application_id=application.id,
        task_type='assessment.interpret',payload=snapshot.model_dump(mode='json'),payload_hash=jobs.digest(snapshot.model_dump_json()),
        idempotency_hash=jobs.digest('assessment:'+str(submission.id)+':'+key),status='queued',attempts=0,max_attempts=settings.job_max_attempts,available_at=job_store.clock(db)))
    if not created and (job.deleted_at is not None or job.task_type!='assessment.interpret' or job.payload!=snapshot.model_dump(mode='json')):
        raise jobs.JobError(409,'Interpretation key belongs to different work')
    if created:
        audit.job_event(db,job,'job.enqueued')
        recruitment_pipeline.on_assessment_job(db,job)
    return job


def links(db):
    """Active external IQ test links only; legacy DISC links are never offered."""
    grouped={"iq":[]}
    for link in link_store.active(db):grouped[link.kind].append({"name":link.name,"url":link.url})
    return grouped


def upload(db,app_id,user_id,kind,provider,images,key):
    application=scope(db,app_id,user_id)
    document_store.lock_application_vacancy(db,application)
    application=document_store.application(db,app_id,lock=True)
    scope(db,app_id,user_id)
    if kind != "iq":
        raise documents.DocumentError(410,"External DISC uploads are retired. Complete the built-in DISC questionnaire.")
    if not (provider in PROVIDERS[kind] or link_store.named(db,kind,provider)) or not 1<=len(images)<=3:raise documents.DocumentError(422,'Choose an assessment provider and one to three images')
    old=store.receipt(db,app_id,key)
    if old:
        old_images=store.images(db,old.id)
        if old.deleted_at or old.kind!=kind or old.provider!=provider or len(old_images)!=len(images) or any(
            row.original_filename!=image[0]['original_filename'] or store.content(db,row.id)!=image[1] for row,image in zip(old_images,images)):
            raise documents.DocumentError(409,'Upload key belongs to a different submission')
        return {'submission_id':old.id,'replayed':True,'completion':application_completion.status(db,app_id),'message':'Assessment received; screening is unaffected.'}
    if not application_policy.can_submit(db,application,kind):
        raise documents.DocumentError(409,"This assessment has already been submitted and is final. You may apply again after six months.")
    vacancy,config,enabled=documents.context(db,application)
    if not enabled:raise documents.DocumentError(409,'An active approved application is required')
    try:application_context.pin(db,application,config,user_id,'candidate_confirmation')
    except application_context.ContextError as error:raise documents.DocumentError(error.status,error.detail) from None
    submission=store.add_submission(db,application_id=app_id,configuration_id=config.id,kind=kind,provider=provider,uploaded_by=user_id,idempotency_key=key)
    for position,image in enumerate(images,1):store.add_image(db,submission.id,position,image)
    actor=next((u for u in store.assigned_users(db,application.vacancy_id) if role_names(db,u.id).intersection({'hr','hiring_manager'})),None)
    if actor:enqueue(db,application,submission,actor.id,'upload')
    audit.record(db,'assessment.submitted',actor_id=user_id,vacancy_id=application.vacancy_id,application_id=app_id,configuration_id=config.id)
    db.commit()
    return {'submission_id':submission.id,'replayed':False,'completion':application_completion.status(db,app_id),'message':'Assessment received. Interpretation runs separately; screening is unaffected.'}


def download(db,app_id,submission_id,image_id,user_id,*,staff=False,admin=False):
    scope(db,app_id,user_id,staff=staff,admin=admin)
    submission=store.submission(db,submission_id)
    image=next((image for image in store.images(db,submission_id) if image.id==image_id),None)
    if submission is None or submission.application_id!=app_id or image is None:raise documents.DocumentError(404,'Image not found')
    data=store.content(db,image.id)
    if data is None:raise documents.DocumentError(404,'Image not found')
    return data,image.media_type


def retry(db,app_id,submission_id,auth,key):
    application=scope(db,app_id,auth.user.id,staff=True)
    document_store.lock_application_vacancy(db,application);document_store.application(db,app_id,lock=True)
    submission=store.submission(db,submission_id)
    if submission is None or submission.application_id!=app_id:raise documents.DocumentError(404,'Assessment not found')
    vacancy,_,active=documents.context(db,application)
    if not active:raise documents.DocumentError(409,'Application is read-only')
    job=enqueue(db,application,submission,auth.user.id,key);db.commit()
    return {'job_id':job.id,'status':job.status}


def process(context,snapshot):
    with context.data_sessions() as db:
        submission=store.submission(db,snapshot.submission_id)
        if submission is None or submission.application_id!=snapshot.application_id or submission.kind!=snapshot.kind or [i.id for i in store.images(db,submission.id)]!=snapshot.image_ids:
            raise ProcessingError('assessment_unavailable')
        images=[store.content(db,identifier) for identifier in snapshot.image_ids];provider=submission.provider
    context.check()
    agent=disc_interpretation if snapshot.kind=='disc' else iq_interpretation
    return agent.run(context,snapshot,[preview(data) for data in images],provider)


def finish(db,job,data):
    snapshot=AssessmentSnapshot.model_validate(job.payload);result=AssessmentResult.model_validate(data)
    if result.submission_id!=snapshot.submission_id or result.kind!=snapshot.kind:raise ValueError('Assessment provenance mismatch')
    submission=store.submission(db,snapshot.submission_id)
    if submission is None or submission.application_id!=job.application_id:raise ValueError('Assessment unavailable')
    result.extracted=validate_report(result.extracted,len(snapshot.image_ids))
    if store.extracted(db,job.id) is None:
        store.save_result(db,job.id,submission.id,result.extracted.model_dump(),result.explanation.model_dump())
        audit.record(db,'assessment.interpreted',actor_id=job.requested_by_id,vacancy_id=job.vacancy_id,application_id=job.application_id,configuration_id=snapshot.configuration_id,job_id=job.id)
    return result.model_dump(mode='json')
