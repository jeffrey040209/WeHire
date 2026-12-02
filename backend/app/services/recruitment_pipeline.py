"""Transactional events join two independent LangGraph workflows.

Graphs dispatch short durable jobs; agent execution remains in the leased worker.
Stage completion atomically advances the graph, checkpoints and queues the next job.
Human waiting states hold no worker. No history scanning or bulk generation.
"""
from app.crud import pipeline as _persistence
from types import SimpleNamespace
from langsmith import tracing_context
from app.core.config import get_settings
from app.core.security import role_names
from app.crud import jobs as job_store,evidence as evidence_store,questionnaires as questionnaire_store,pipeline as store,vacancies as vacancy_store
from app.schemas.scorecard import GenerationRequest
from app.schemas.questionnaire import GenerationRequest as QuestionRequest
from app.schemas.review import RecommendationRequest
from app.services import review
from app.schemas.matching import MatchingRequest
from app.services import scorecards,questionnaires,evidence,matching,jobs,vacancies,audit
from app.workflows import vacancy_graph,screening_graph
from app.workflows.checkpoints import TransactionalSaver


def enabled():return get_settings().recruitment_automation_enabled

def actor(db,run):
    user=job_store.user(db,run.actor_id)
    if user is None or not role_names(db,user.id).intersection({'hr','hiring_manager'}) or job_store.scoped_vacancy(db,user.id,run.vacancy_id) is None:
        raise jobs.JobError(409,'Assigned staff access is required to resume this run')
    return SimpleNamespace(user=user,roles=role_names(db,user.id))


def new(db,kind,vacancy_id,configuration_id,actor_id,*,document=None):
    key=f'{kind}:{document.id}' if document else f'{kind}:{configuration_id}'
    run=store.by_scope(db,key)
    if run:return run
    run=_persistence.make_run(scope_key=key,kind=kind,vacancy_id=vacancy_id,configuration_id=configuration_id,
        application_id=document.application_id if document else None,document_id=document.id if document else None,
        actor_id=actor_id,status='pending',state={})
    _persistence.add_record(db, run);db.flush()
    audit.record(db,'pipeline.created',actor_id=actor_id,vacancy_id=vacancy_id,application_id=run.application_id,configuration_id=configuration_id)
    return run


def on_brief(db,vacancy,configuration,actor_id):
    if not enabled() or not (configuration.seniority and (configuration.jd or configuration.responsibilities) and configuration.location and configuration.employment_type):return
    run=new(db,'vacancy',vacancy.id,configuration.id,actor_id)
    _persistence.assign_value(run, ('actor_id',), actor_id)
    # Changed drafts need explicit new generation, never apply an old proposal.
    if run.state.get('revision')!=configuration.revision:
        _persistence.assign_value(run, ('stage_job_id',), None);_persistence.assign_value(run, ('state',), {'generation':run.state.get('generation',0)+1});_persistence.assign_value(run, ('status',), 'pending')
    safe_advance(db,run)


def on_approval(db,vacancy,configuration,actor_id):
    if not enabled():return
    run=new(db,'vacancy',vacancy.id,configuration.id,actor_id)
    _persistence.assign_value(run, ('actor_id',), actor_id);_persistence.assign_value(run, ('stage_job_id',), None)
    safe_advance(db,run)


def on_upload(db,application,document):
    if not enabled():return
    # The upload owns no staff privileges. The run uses an actual assigned active staff account.
    ids=_persistence.assigned_active_user_ids(db, application)
    user_id=next((i for i in ids if role_names(db,i).intersection({'hr','hiring_manager'})),None)
    if user_id is None:
        run=new(db,'screening',application.vacancy_id,document.configuration_id,application.candidate_user_id,document=document)
        _persistence.assign_value(run, ('status',), 'blocked');_persistence.assign_value(run, ('state',), {'error':'staff_assignment_required'});return
    run=new(db,'screening',application.vacancy_id,document.configuration_id,user_id,document=document)
    safe_advance(db,run)


def inspect(db,run):
    auth=actor(db,run)
    config=vacancy_store.configuration(db,run.vacancy_id,run.configuration_id)
    if config is None:raise jobs.JobError(409,'Pinned configuration unavailable')
    stage=job_store.get(db,run.stage_job_id) if run.stage_job_id else None
    if stage and stage.status in {'queued','running'}:return {'route':'waiting' if run.kind=='vacancy' else 'finished','status':'processing','job_id':stage.id}
    if stage and stage.status=='failed':return {'route':'waiting' if run.kind=='vacancy' else 'finished','status':'failed','job_id':stage.id,'error':stage.failure_code}
    if run.kind=='vacancy':
        if config.status=='draft':
            if stage and stage.task_type.startswith('scorecard.') and (scorecards.current(db,stage) or scorecards.store.receipt(db,stage.id)):
                return {'route':'waiting','status':'awaiting_scorecard_review','job_id':stage.id}
            return {'route':'scorecard','status':'pending'}
        if questionnaire_store.published(db,config.id) or not vacancy_store.rules(db,config.id):return {'route':'waiting','status':'ready'}
        if stage and stage.task_type.startswith('questionnaire.') and questionnaires.current(db,stage):return {'route':'waiting','status':'awaiting_question_review','job_id':stage.id}
        return {'route':'questions','status':'pending'}
    document=_persistence.document_for_run(db, run)
    if document is None or document.configuration_id!=run.configuration_id:raise jobs.JobError(409,'Pinned document unavailable')
    if stage and stage.task_type=='resume.recommend':return {'route':'finished','status':'ready','job_id':stage.id}
    if stage and stage.task_type=='resume.match':
        completed=matching.store.result(db,stage.id)
        if completed is None:raise jobs.JobError(409,'Matching result unavailable')
        return {'route':'recommend','status':'pending','job_id':stage.id,'screening_result_id':completed.id}
    if run.state.get('screening_result_id'):return {'route':'recommend','status':'pending','screening_result_id':run.state['screening_result_id']}
    extractions=evidence_store.runs(db,document.id)
    if stage and stage.task_type=='resume.extract':
        extractions=[e for e in extractions if e.job_id==stage.id]
    if run.state.get('extraction_id'):
        extractions=[e for e in extractions if e.id==run.state['extraction_id']]
        if not extractions:raise jobs.JobError(409,'Pinned extraction unavailable')
    if extractions:return {'route':'match','status':'pending','extraction_id':extractions[0].id}
    return {'route':'extract','status':'pending'}


def dispatch(db,run,stage,state):
    auth=actor(db,run);key=f'pipeline-{run.id}-{stage}-{run.state.get("generation",0)}'
    if stage=='scorecard':
        config=vacancy_store.configuration(db,run.vacancy_id,run.configuration_id)
        result=scorecards.enqueue(db,auth,run.vacancy_id,config.id,GenerationRequest(revision=config.revision),key,commit=False)
    elif stage=='questions':result=questionnaires.enqueue(db,auth,run.vacancy_id,run.configuration_id,QuestionRequest(),key,commit=False)
    elif stage=='extract':result=evidence.enqueue(db,auth,run.application_id,run.document_id,key,commit=False)
    elif stage=='recommend':
        completed=review.store.screening(db,state['screening_result_id'])
        if completed is None:raise jobs.JobError(409,'Matching result unavailable')
        result=review.enqueue(db,auth,run.application_id,RecommendationRequest(screening_result_id=completed.id),key,commit=False)
    else:result=matching.enqueue(db,auth,run.application_id,run.document_id,MatchingRequest(extraction_id=state['extraction_id']),key,commit=False)
    _persistence.assign_value(run, ('stage_job_id',), result['id'])
    return {'status':'processing','job_id':result['id'],'error':None}


def advance(db,run):
    # Caller holds vacancy lock before this row lock: same order as job completion.
    # Persist caller changes before refreshing this locked ORM row.
    db.flush()
    _persistence.lock_run(db, run)
    config=vacancy_store.configuration(db,run.vacancy_id,run.configuration_id)
    _persistence.assign_value(run, ('state',), {**run.state,'revision':config.revision if config else None})
    routes=['scorecard','questions'] if run.kind=='vacancy' else ['extract','match','recommend']
    end='waiting' if run.kind=='vacancy' else 'finished'
    nodes={'inspect':lambda state:inspect(db,run),end:lambda state:{}}
    nodes.update({stage:(lambda state,stage=stage:dispatch(db,run,stage,state)) for stage in routes})
    # Synchronous durability is required: the Session must never cross graph executor threads.
    saver=TransactionalSaver(db,run.id)
    graph=(vacancy_graph if run.kind=='vacancy' else screening_graph).build(nodes,saver)
    with tracing_context(enabled=False,parent=False):
        result=graph.invoke({'run_id':run.id,**{k:v for k,v in run.state.items() if k in {'status','job_id','extraction_id','screening_result_id','error'}}},
        {'configurable':{'thread_id':str(run.id)},'durability':'sync'},durability='sync')
    saver.flush()
    _persistence.assign_value(run, ('status',), result['status']);_persistence.assign_value(run, ('state',), {**run.state,**result})
    audit.record(db,'pipeline.advanced',actor_id=run.actor_id,vacancy_id=run.vacancy_id,
        application_id=run.application_id,configuration_id=run.configuration_id,job_id=run.stage_job_id)
    db.flush()


def on_job(db,job):
    if not enabled():return
    run=_persistence.run_for_job(db, job)
    if run:safe_advance(db,run)


def on_publication(db,configuration_id):
    if not enabled():return
    run=store.by_scope(db,f'vacancy:{configuration_id}')
    if run:safe_advance(db,run)


def summary(db,run):
    job=job_store.get(db,run.stage_job_id) if run.stage_job_id else None
    return {'id':run.id,'kind':run.kind,'configuration_id':run.configuration_id,'application_id':run.application_id,
        'document_id':run.document_id,'status': 'failed' if job and job.status=='failed' else run.status,
        'job_id':run.stage_job_id,'stage':job.task_type if job else None,'failure_code':job.failure_code if job and job.status=='failed' else run.state.get('error'),
        'superseded':bool(run.document_id and evidence.superseded(db,_persistence.document_for_summary(db, run)))}


def safe_advance(db,run):
    try:
        with db.begin_nested():advance(db,run)
    except jobs.JobError:
        _persistence.assign_value(run, ('status',), 'blocked');_persistence.assign_value(run, ('state',), {**run.state,'error':'inputs_or_provider_unavailable'})
        db.flush()


def guard_manual(db,configuration_id,document_id=None):
    if not enabled():return
    scope=f'screening:{document_id}' if document_id else f'vacancy:{configuration_id}'
    run=store.by_scope(db,scope)
    job=job_store.get(db,run.stage_job_id) if run and run.stage_job_id else None
    if job and job.status in {'queued','running'}:
        raise jobs.JobError(409,'This workflow already has processing in progress; inspect its run before retrying')


def on_manual(db,job):
    if not enabled():return
    document=_persistence.document_for_job(db, job) if job.application_id else None
    run=new(db,'screening' if document else 'vacancy',job.vacancy_id,job.payload['configuration_id'],job.requested_by_id,document=document)
    _persistence.assign_value(run, ('actor_id',), job.requested_by_id);_persistence.assign_value(run, ('stage_job_id',), job.id);_persistence.assign_value(run, ('status',), 'processing')
    _persistence.assign_value(run, ('state',), {**run.state,'screening_result_id':None,'revision':job.payload['source_revision'],'generation':run.state.get('generation',0)+1})
