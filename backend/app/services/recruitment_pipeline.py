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
from app.schemas.quality import QualityRequest
from app.schemas.drafting import DEFAULT_INTERVIEW_QUESTION_COUNT, DraftRequest
from app.schemas.salary import ResearchRequest
from app.schemas.pipeline import PreparationRequest
from app.services import review
from app.schemas.matching import MatchingRequest
from app.services import scorecards,questionnaires,evidence,matching,jobs,vacancies,audit,drafting,salary,quality
from app.prompts.quality_validation import feedback
from app.workflows import vacancy_graph,screening_graph,assessment_graph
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


def start(db, auth, vacancy_id, configuration_id, request):
    """Start once on explicit opt-in; never process historical records in bulk."""
    vacancy = vacancies.scoped(db, vacancy_id, auth.user.id, lock=True)
    config = vacancies.get_version(db, vacancy, configuration_id)
    vacancies.editable(vacancy)
    vacancies.ensure_draft(config, request.revision)
    if not enabled():
        raise jobs.JobError(409, "Recruitment automation is disabled")
    options = request.model_dump(mode="json")
    run = new(db, 'vacancy', vacancy_id, configuration_id, auth.user.id)
    if run.state.get('options') == options:
        return summary(db, run)
    if store.active_configuration_jobs(db, vacancy_id, configuration_id):
        raise jobs.JobError(409, "Preparation is already processing; wait before starting a different plan")
    # Explicit starts can adopt an existing manual brief, never approve any generated output.
    _persistence.assign_value(run, ('actor_id',), auth.user.id)
    _persistence.assign_value(run, ('stage_job_id',), None)
    _persistence.assign_value(run, ('state',), {'options': options, 'expected_revision': config.revision,
        'generation': run.state.get('generation', 0) + 1})
    advance(db, run)
    return summary(db, run)


def preparation_route(db, run, config):
    options = run.state['options']
    if config.revision != run.state.get('expected_revision'):
        raise jobs.JobError(409, "Role changed outside preparation; explicitly start a fresh plan")
    if options['draft_vacancy'] and not run.state.get('draft_applied'):
        job_id = run.state.get('vacancy_draft_job_id')
        return {'route': 'waiting', 'status': 'awaiting_vacancy_review', 'job_id': job_id} if job_id else {'route': 'vacancy_draft', 'status': 'pending'}
    if options.get('salary') and not run.state.get('salary_resolved'):
        job_id = run.state.get('salary_job_id')
        return {'route': 'waiting', 'status': 'awaiting_salary_review', 'job_id': job_id} if job_id else {'route': 'salary', 'status': 'pending'}
    return None


def after_questions(db, run, config):
    # The old role-level interview drafts are shown nowhere any more (the Interview tab writes its Technical
    # questions on approval instead), so they run only when a preparation plan explicitly asks for them.
    if not run.state.get('options', {}).get('draft_interviews', False):
        return {'route': 'waiting', 'status': 'ready'}
    job_id = run.state.get('interview_job_id')
    if not job_id:
        return {'route': 'interview', 'status': 'pending'}
    job = job_store.get(db, job_id)
    question_set = drafting.store.question_set(db, job_id)
    if job is None or not drafting.current(db, job):
        raise jobs.JobError(409, "Interview inputs changed")
    if job.status in {'queued', 'running'}:
        return {'route': 'waiting', 'status': 'processing', 'job_id': job_id}
    if job.status == 'failed':
        return {'route': 'waiting', 'status': 'failed', 'job_id': job_id, 'error': job.failure_code}
    return {'route': 'waiting', 'status': 'ready' if question_set and question_set.saved_by else 'awaiting_interview_review', 'job_id': job_id}


def on_reviewed_stage(db, job, stage, actor_id, *, previous_revision=None):
    """Resume only after an existing domain service completed its authorised human action."""
    run = store.by_scope(db, f'vacancy:{job.payload["configuration_id"]}')
    if run and run.state.get(f'{stage}_job_id') == job.id:
        config = vacancy_store.configuration(db, job.vacancy_id, run.configuration_id)
        flags = {'vacancy_draft': 'draft_applied', 'salary': 'salary_resolved'}
        changes = {flags[stage]: True} if stage in flags else {}
        _persistence.assign_value(run, ('state',), {**run.state, **changes, 'expected_revision': config.revision})
        _persistence.assign_value(run, ('actor_id',), actor_id)
        # Reviewing the interview sibling must not discard a still-pending questionnaire.
        if run.stage_job_id == job.id:
            _persistence.assign_value(run, ('stage_job_id',), None)
        if enabled():
            safe_advance(db, run)
        else:
            _persistence.assign_value(run, ('status',), 'blocked')
            _persistence.assign_value(run, ('state',), {**run.state, 'error': 'automation_paused'})
    # A separately applied salary changes only advertised pay. Advance the plan's
    # revision fence only if it was current before this transaction; never mask a
    # prior role edit or replace the plan's stage/job ownership.
    if stage == 'salary' and run and run.state.get('options') and previous_revision is not None:
        if run.state.get('expected_revision') == previous_revision:
            config = vacancy_store.configuration(db, job.vacancy_id, run.configuration_id)
            _persistence.assign_value(run, ('state',), {**run.state, 'expected_revision': config.revision})
    # Independently requested manual tasks also use checkpointed graph status.
    auxiliary = store.by_scope(db, f'auxiliary:{job.id}')
    if auxiliary:
        _persistence.assign_value(auxiliary, ('state',), {**auxiliary.state, 'reviewed': True})
        if enabled(): safe_advance(db, auxiliary)
        else: _persistence.assign_value(auxiliary, ('status',), 'ready')
    if stage == 'vacancy_draft' and (run is None or not run.state.get('options')):
        # A standalone reviewed proposal joins the same preparation path as a saved manual brief.
        # Explicit plans above retain their salary/review gates and stage ordering.
        vacancy = vacancies.scoped(db, job.vacancy_id, actor_id)
        configuration = vacancy_store.configuration(db, job.vacancy_id, job.payload['configuration_id'])
        on_brief(db, vacancy, configuration, actor_id)


def on_auxiliary(db, job):
    if not enabled(): return
    run = store.by_scope(db, f'vacancy:{job.payload["configuration_id"]}')
    if run and job.task_type != 'salary.research' and job.application_id is None and (run.state.get('options') or
            (job.task_type.startswith('interview.') and config_is_approved(db, run))):
        stage = {'vacancy': 'vacancy_draft', 'interview': 'interview', 'salary': 'salary'}[job.task_type.split('.')[0]]
        old = job_store.get(db, run.stage_job_id) if run.stage_job_id else None
        sibling_interview = stage == 'interview' and config_is_approved(db, run)
        if old and old.id != job.id and old.status in {'queued', 'running'} and not sibling_interview:
            raise jobs.JobError(409, "Preparation already has processing in progress")
        config = vacancy_store.configuration(db, job.vacancy_id, run.configuration_id)
        reset = {}
        if stage == 'vacancy_draft':
            reset = {'draft_applied': False, 'salary_resolved': False, 'salary_job_id': None, 'interview_job_id': None}
        _persistence.assign_value(run, ('state',), {**run.state, **reset, f'{stage}_job_id': job.id,
            'expected_revision': config.revision, 'generation': run.state.get('generation', 0)+1})
        if not sibling_interview:
            _persistence.assign_value(run, ('stage_job_id',), job.id)
        _persistence.assign_value(run, ('actor_id',), job.requested_by_id)
        safe_advance(db, run)
        return
    on_independent(db, job)


def on_independent(db, job):
    key = f'auxiliary:{job.id}'
    auxiliary = store.by_scope(db, key)
    if auxiliary is None:
        auxiliary = _persistence.make_run(scope_key=key, kind='auxiliary', vacancy_id=job.vacancy_id,
            configuration_id=job.payload['configuration_id'], application_id=job.application_id,
            actor_id=job.requested_by_id, stage_job_id=job.id, state={}, status='processing')
        _persistence.add_record(db, auxiliary); db.flush()
        audit.record(db, 'pipeline.created', actor_id=job.requested_by_id, vacancy_id=job.vacancy_id,
            configuration_id=auxiliary.configuration_id, application_id=job.application_id)
    safe_advance(db, auxiliary)


def on_brief(db,vacancy,configuration,actor_id):
    if not enabled() or configuration.status != 'draft':return
    if vacancies.brief_errors({key: getattr(configuration, key) for key in vacancies.REQUIRED_BRIEF_FIELDS}):return
    run=new(db,'vacancy',vacancy.id,configuration.id,actor_id)
    _persistence.assign_value(run, ('actor_id',), actor_id)
    if run.state.get('options'):
        # A manually edited brief invalidates pending proposal inputs; do not silently regenerate.
        safe_advance(db, run)
        return
    # A saved brief may change while a worker owns the prior snapshot. Let that
    # job finish, then inspect will queue the new context without duplicate work.
    active = scorecards.store.active(db, vacancy.id, configuration.id)
    if active:
        _persistence.assign_value(run, ('stage_job_id',), active.id)
        safe_advance(db, run)
        return
    # Changed drafts need explicit new generation, never apply an old proposal.
    if run.state.get('revision')!=configuration.revision:
        _persistence.assign_value(run, ('stage_job_id',), None);_persistence.assign_value(run, ('state',), {'generation':run.state.get('generation',0)+1});_persistence.assign_value(run, ('status',), 'pending')
    safe_advance(db,run)


def on_approval(db,vacancy,configuration,actor_id,*,interview_job_id=None):
    """interview_job_id: interview questions already copied onto this version, so none are drafted."""
    run=store.by_scope(db,f'vacancy:{configuration.id}')
    if not enabled() and run is None:return
    run=run or new(db,'vacancy',vacancy.id,configuration.id,actor_id)
    if interview_job_id:
        _persistence.assign_value(run, ('state',), {**run.state, 'interview_job_id': interview_job_id})
    options=run.state.get('options')
    if options and ((options['draft_vacancy'] and not run.state.get('draft_applied')) or
                    (options.get('salary') and not run.state.get('salary_resolved'))):
        raise vacancies.VacancyError(409,'Review/apply the preparation proposals before approving the configuration')
    _persistence.assign_value(run, ('actor_id',), actor_id);_persistence.assign_value(run, ('stage_job_id',), None)
    if run.state.get('options'):
        _persistence.assign_value(run, ('state',), {**run.state, 'expected_revision': configuration.revision})
    if enabled(): safe_advance(db,run)
    else:
        _persistence.assign_value(run, ('status',), 'blocked')
        _persistence.assign_value(run, ('state',), {**run.state,'error':'automation_paused'})


def on_assessment_job(db,job):
    # Assessment uploads are an independent event even when screening automation is disabled.
    key=f'assessment:{job.payload["submission_id"]}'
    run=store.by_scope(db,key)
    if run is None:
        run=_persistence.make_run(scope_key=key,kind='assessment',vacancy_id=job.vacancy_id,
            configuration_id=job.payload['configuration_id'],application_id=job.application_id,
            actor_id=job.requested_by_id,stage_job_id=job.id,status='processing',state={})
        _persistence.add_record(db,run);db.flush()
        audit.record(db,'pipeline.created',actor_id=job.requested_by_id,vacancy_id=job.vacancy_id,application_id=job.application_id,configuration_id=run.configuration_id)
    else:
        _persistence.assign_value(run,('actor_id',),job.requested_by_id)
        _persistence.assign_value(run,('stage_job_id',),job.id)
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
    vacancy=vacancies.scoped(db,run.vacancy_id,auth.user.id)
    try: vacancies.editable(vacancy)
    except vacancies.VacancyError: raise jobs.JobError(409,'Vacancy is archived') from None
    config=vacancy_store.configuration(db,run.vacancy_id,run.configuration_id)
    if config is None:raise jobs.JobError(409,'Pinned configuration unavailable')
    if run.kind == 'vacancy' and config.status == 'approved' and not questionnaire_store.published(db,config.id):
        question_id = run.state.get('questions_job_id')
        if question_id:
            _persistence.assign_value(run, ('stage_job_id',), question_id)
    stage=job_store.get(db,run.stage_job_id) if run.stage_job_id else None
    if stage and stage.status in {'queued','running'}:return {'route':'finished' if run.kind in {'screening','assessment'} else 'waiting','status':'processing','job_id':stage.id}
    if stage and stage.status=='failed':return {'route':'finished' if run.kind in {'screening','assessment'} else 'waiting','status':'failed','job_id':stage.id,'error':stage.failure_code}
    if run.kind == 'assessment':
        if stage is None:raise jobs.JobError(409,'Assessment task unavailable')
        return {'route':'finished','status':'ready','job_id':stage.id}
    if run.kind == 'auxiliary':
        if stage is None:
            raise jobs.JobError(409, "Task unavailable")
        if run.state.get('reviewed'):
            return {'route': 'waiting', 'status': 'ready', 'job_id': stage.id}
        if stage.task_type.startswith('scorecard.'):
            if scorecards.store.receipt(db, stage.id):
                return {'route': 'waiting', 'status': 'ready', 'job_id': stage.id}
            if not scorecards.current(db, stage):
                raise jobs.JobError(409, "Scorecard inputs changed")
            return {'route': 'waiting', 'status': 'awaiting_scorecard_review', 'job_id': stage.id}
        if stage.task_type == 'salary.research':
            _, current_config, _ = salary.record(db, auth, run.vacancy_id, run.configuration_id, stage.id)
            if salary.view(db, auth, stage, current_config)['stale']:
                raise jobs.JobError(409, "Research inputs changed")
            status = 'awaiting_salary_review'
        else:
            if not drafting.current(db, stage):
                raise jobs.JobError(409, "Draft inputs changed")
            status = 'awaiting_vacancy_review' if stage.task_type.startswith('vacancy.') else 'awaiting_interview_review'
        return {'route': 'waiting', 'status': status, 'job_id': stage.id}
    if run.kind=='vacancy':
        if run.state.get('options'):
            route = preparation_route(db, run, config)
            if route: return route
        if config.status=='draft':
            if stage and stage.task_type.startswith('scorecard.') and (scorecards.current(db,stage) or scorecards.store.receipt(db,stage.id)):
                return {'route':'waiting','status':'awaiting_scorecard_review','job_id':stage.id}
            return {'route':'scorecard','status':'pending'}
        if questionnaire_store.published(db,config.id) or not vacancy_store.rules(db,config.id):
            outcome = after_questions(db,run,config)
            if outcome.get('job_id'):
                _persistence.assign_value(run, ('stage_job_id',), outcome['job_id'])
            return outcome
        if stage and stage.task_type.startswith('questionnaire.') and questionnaires.current(db,stage):return {'route':'waiting','status':'awaiting_question_review','job_id':stage.id}
        return {'route':'questions','status':'pending'}
    document=_persistence.document_for_run(db, run)
    if document is None or document.configuration_id!=run.configuration_id:raise jobs.JobError(409,'Pinned document unavailable')
    if stage and stage.task_type=='resume.validate':
        checked=quality.store.by_job(db,stage.id)
        if checked is None:raise jobs.JobError(409,'Validation result unavailable')
        if checked.rerun_target and run.state.get('quality_round',0)==0:
            # One bounded rerun of the stage the validator found unreliable, with its critical notes.
            _persistence.assign_value(run,('state',),{**run.state,'quality_round':1,'quality_rerun':checked.rerun_target,
                'quality_feedback':feedback(checked.data['issues'])})
            if checked.rerun_target=='matching':
                screening=review.store.screening(db,review.store.recommendation(db,checked.recommendation_id).screening_result_id)
                return {'route':'match','status':'pending','extraction_id':screening.extraction_id}
            return {'route':'recommend','status':'pending','screening_result_id':review.store.recommendation(db,checked.recommendation_id).screening_result_id}
        return {'route':'finished','status':'ready','job_id':stage.id}
    if stage and stage.task_type=='resume.recommend':
        recommended=review.store.by_job(db,stage.id)
        if recommended is None:raise jobs.JobError(409,'Recommendation unavailable')
        if recommended.category=='processing_issue':return {'route':'finished','status':'ready','job_id':stage.id}
        return {'route':'validate','status':'pending','job_id':stage.id,'recommendation_id':recommended.id}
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
    round_=run.state.get('quality_round',0)
    if round_:key+=f'-q{round_}'
    rerun=run.state.get('quality_feedback',[]) if round_ else []
    if stage in {'vacancy_draft', 'interview', 'salary'}:
        config = vacancy_store.configuration(db, run.vacancy_id, run.configuration_id)
        options = run.state.get('options', {})
        if stage == 'salary':
            # Historical plans may contain the retired manual band inputs. Only ignore those keys.
            salary_options = {key: value for key, value in options['salary'].items()
                if key not in {'internal_min', 'internal_max'}}
            request = ResearchRequest.model_validate({**salary_options, 'revision': config.revision})
            result = salary.enqueue(db, auth, run.vacancy_id, config.id, request, key, commit=False)
        else:
            result = drafting.enqueue(db, auth, run.vacancy_id, config.id,
                'vacancy' if stage == 'vacancy_draft' else 'interview',
                DraftRequest(revision=config.revision, short_brief=options['short_brief'] if stage == 'vacancy_draft' else '',
                    question_count=options.get('question_count', DEFAULT_INTERVIEW_QUESTION_COUNT)), key, commit=False)
        _persistence.assign_value(run, ('state',), {**run.state, f'{stage}_job_id': result['id']})
    elif stage=='scorecard':
        config=vacancy_store.configuration(db,run.vacancy_id,run.configuration_id)
        result=scorecards.enqueue(db,auth,run.vacancy_id,config.id,GenerationRequest(revision=config.revision),key,commit=False)
    elif stage=='questions':
        result=questionnaires.enqueue(db,auth,run.vacancy_id,run.configuration_id,QuestionRequest(),key,commit=False)
        _persistence.assign_value(run, ('state',), {**run.state, 'questions_job_id': result['id']})
        if run.state.get('options', {}).get('draft_interviews', False) and not run.state.get('interview_job_id'):
            # Enqueue both under the approval transaction. Actual model execution is
            # independent and leased to separate workers, never run in graph threads.
            dispatch(db,run,'interview',{})
    elif stage=='extract':result=evidence.enqueue(db,auth,run.application_id,run.document_id,key,commit=False)
    elif stage=='recommend':
        completed=review.store.screening(db,state['screening_result_id'])
        if completed is None:raise jobs.JobError(409,'Matching result unavailable')
        result=review.enqueue(db,auth,run.application_id,RecommendationRequest(screening_result_id=completed.id),key,commit=False,
            quality_feedback=rerun if run.state.get('quality_rerun')=='recommendation' else ())
    elif stage=='validate':
        result=quality.enqueue(db,auth,run.application_id,QualityRequest(recommendation_id=state['recommendation_id']),key,commit=False,
            round=round_,allow_rerun=round_==0)
    else:result=matching.enqueue(db,auth,run.application_id,run.document_id,MatchingRequest(extraction_id=state['extraction_id']),key,commit=False,
        quality_feedback=rerun if run.state.get('quality_rerun')=='matching' else ())
    _persistence.assign_value(run, ('stage_job_id',), result['id'])
    return {'status':'processing','job_id':result['id'],'error':None}


def advance(db,run):
    # Caller holds vacancy lock before this row lock: same order as job completion.
    # Persist caller changes before refreshing this locked ORM row.
    db.flush()
    _persistence.lock_run(db, run)
    config=vacancy_store.configuration(db,run.vacancy_id,run.configuration_id)
    _persistence.assign_value(run, ('state',), {**run.state,'revision':config.revision if config else None})
    routes=['vacancy_draft','salary','scorecard','questions','interview'] if run.kind=='vacancy' else [] if run.kind in {'auxiliary','assessment'} else ['extract','match','recommend','validate']
    end='finished' if run.kind in {'screening','assessment'} else 'waiting'
    nodes={'inspect':lambda state:inspect(db,run),end:lambda state:{}}
    nodes.update({stage:(lambda state,stage=stage:dispatch(db,run,stage,state)) for stage in routes})
    # Synchronous durability is required: the Session must never cross graph executor threads.
    saver=TransactionalSaver(db,run.id)
    graph=(assessment_graph if run.kind=='assessment' else screening_graph if run.kind=='screening' else vacancy_graph).build(nodes,saver)
    with tracing_context(enabled=False,parent=False):
        result=graph.invoke({'run_id':run.id,**{k:v for k,v in run.state.items() if k in {'status','job_id','extraction_id','screening_result_id','recommendation_id','error'}}},
        {'configurable':{'thread_id':str(run.id)},'durability':'sync'},durability='sync')
    saver.flush()
    _persistence.assign_value(run, ('status',), result['status']);_persistence.assign_value(run, ('state',), {**run.state,**result})
    audit.record(db,'pipeline.advanced',actor_id=run.actor_id,vacancy_id=run.vacancy_id,
        application_id=run.application_id,configuration_id=run.configuration_id,job_id=run.stage_job_id)
    db.flush()


def on_job(db,job):
    if not enabled() and job.task_type!="assessment.interpret":return
    run=_persistence.run_for_job(db, job)
    if run:safe_advance(db,run)


def on_publication(db,configuration_id):
    if not enabled():return
    run=store.by_scope(db,f'vacancy:{configuration_id}')
    if run:safe_advance(db,run)


def summary(db,run):
    job=job_store.get(db,run.stage_job_id) if run.stage_job_id else None
    # A finished stage always moves its run on in the same transaction; a run still processing after its stage
    # finished missed that step, so staff get Resume instead of a spinner that never ends.
    stalled=run.status=='processing' and job is not None and job.status=='succeeded'
    return {'id':run.id,'kind':run.kind,'configuration_id':run.configuration_id,'application_id':run.application_id,
        'document_id':run.document_id,'automated_preparation':bool(run.state.get('options')), 'status': 'failed' if job and job.status=='failed' else 'blocked' if stalled else run.status,
        'job_id':run.stage_job_id,'stage':job.task_type if job else None,'failure_code':job.failure_code if job and job.status=='failed' else 'stalled' if stalled else run.state.get('error'),
        'superseded':bool(run.document_id and evidence.superseded(db,_persistence.document_for_summary(db, run)))}


def safe_advance(db,run):
    try:
        with db.begin_nested():advance(db,run)
    except jobs.JobError:
        _persistence.assign_value(run, ('status',), 'blocked');_persistence.assign_value(run, ('state',), {**run.state,'error':'inputs_or_provider_unavailable'})
        db.flush()


def adopt_completed(db, run, failed):
    """Point a screening run whose stage failed at a later successful job for the same stage and resume.
    Manual recommendation requests made before they joined the run could redo a failed stage without
    the run noticing; resuming should continue from that result rather than pay for the stage again."""
    if run.kind != 'screening' or not run.application_id:
        return False
    newer = _persistence.newer_succeeded(db, run.application_id, failed.task_type, failed.id)
    if newer is None or newer.payload.get('document_id') != run.document_id:
        return False
    _persistence.assign_value(run, ('stage_job_id',), newer.id)
    return True


def config_is_approved(db, run):
    config = vacancy_store.configuration(db, run.vacancy_id, run.configuration_id)
    return bool(config and config.status == 'approved')


def guard_manual(db,configuration_id,document_id=None,*,stage=None):
    if not enabled():return
    scope=f'screening:{document_id}' if document_id else f'vacancy:{configuration_id}'
    run=store.by_scope(db,scope)
    if stage == 'interview' and run and config_is_approved(db, run):
        sibling = job_store.get(db, run.state['interview_job_id']) if run.state.get('interview_job_id') else None
        if sibling and sibling.status in {'queued', 'running'}:
            raise jobs.JobError(409,'Interview generation is already in progress')
        return
    job=job_store.get(db,run.stage_job_id) if run and run.stage_job_id else None
    parallel = bool(job and ((stage == 'salary' and job.task_type.startswith('scorecard.')) or
        (stage == 'scorecard' and job.task_type == 'salary.research')))
    if stage == 'salary' and (run is None or (not run.state.get('options') and
            (job is None or job.status not in {'queued', 'running'}))):
        return
    if parallel:
        return
    if stage and run and run.state.get('options'):
        config=vacancy_store.configuration(db,run.vacancy_id,configuration_id)
        options=run.state['options']
        expected=('vacancy_draft' if options['draft_vacancy'] and not run.state.get('draft_applied') else
            'salary' if options.get('salary') and not run.state.get('salary_resolved') else
            'scorecard' if config.status=='draft' else
            'questions' if vacancy_store.rules(db,config.id) and not questionnaire_store.published(db,config.id) else 'interview')
        if stage != expected and not (stage=='vacancy_draft' and config.status=='draft'):
            raise jobs.JobError(409,'Complete the current preparation review before starting this stage')
    job=job_store.get(db,run.stage_job_id) if run and run.stage_job_id else None
    if job and job.status in {'queued','running'}:
        raise jobs.JobError(409,'This workflow already has processing in progress; inspect its run before retrying')


def on_manual(db,job):
    if not enabled():return
    document=_persistence.document_for_job(db, job) if job.application_id else None
    existing = store.by_scope(db, f'vacancy:{job.payload["configuration_id"]}') if not document else None
    active = job_store.get(db, existing.stage_job_id) if existing and existing.stage_job_id else None
    if job.task_type.startswith('scorecard.') and active and active.task_type == 'salary.research' and active.status in {'queued', 'running'}:
        on_independent(db, job)
        return
    run=new(db,'screening' if document else 'vacancy',job.vacancy_id,job.payload['configuration_id'],job.requested_by_id,document=document)
    _persistence.assign_value(run, ('actor_id',), job.requested_by_id);_persistence.assign_value(run, ('stage_job_id',), job.id);_persistence.assign_value(run, ('status',), 'processing')
    if job.task_type.startswith('questionnaire.'):
        _persistence.assign_value(run, ('state',), {**run.state, 'questions_job_id': job.id})
    # A manual recommendation keeps its screening result, so a failed attempt retries only that stage.
    kept = job.payload.get('screening_result_id') if job.task_type == 'resume.recommend' else None
    _persistence.assign_value(run, ('state',), {**run.state,'screening_result_id':kept,'quality_round':0,'quality_rerun':None,'quality_feedback':[],'revision':job.payload['source_revision'],'expected_revision':job.payload['source_revision'],'generation':run.state.get('generation',0)+1})
