"""Checkpointed graph scheduling with fake provider responses only."""
from types import SimpleNamespace
import pytest
from sqlalchemy import select,func
from test_auth import harness
from test_vacancies import created,headers
from test_matching_api import setup as resume_setup
from app.models import RecruitmentRun,GraphCheckpoint,ProcessingJob
from app.services import recruitment_pipeline as pipeline,jobs
from app.crud import jobs as job_store
from pydantic import SecretStr
from app.services import drafting, salary, discovery
from app.schemas.drafting import ReviewRequest, DraftRequest
from test_drafting_postgresql import setup, auth, model
from test_drafting import proposal
from test_salary import tool_plan, interpretation, source_rows
from app.schemas.pipeline import PreparationRequest
from app.schemas.salary import ResearchReview
from app.agents.model_client import AlibabaProvider
from app.tools.tavily_search import TavilySearch
from concurrent.futures import ThreadPoolExecutor
from app.api.routes.pipeline import resume


def test_vacancy_graph_checkpoint_and_replay(harness,monkeypatch):
    h=harness
    # Existing fixtures create a manual draft before opt-in: historical records stay idle.
    vacancy,version,head=created(h)
    assert h.db.scalar(select(func.count()).select_from(RecruitmentRun))==0
    h.settings.recruitment_automation_enabled=True
    monkeypatch.setattr(pipeline,'get_settings',lambda:h.settings)
    h.settings.llm_api_key=SecretStr('synthetic-key')
    monkeypatch.setattr(scorecards,'get_settings',lambda:h.settings)
    record=vacancies.get_version(h.db,vacancies.scoped(h.db,vacancy['id'],h.users['hr'].id),version['id'])
    pipeline.on_brief(h.db,vacancies.scoped(h.db,vacancy['id'],h.users['hr'].id),record,h.users['hr'].id);h.db.commit()
    run=h.db.scalar(select(RecruitmentRun));assert run.status=='processing'
    assert h.db.scalar(select(func.count()).select_from(GraphCheckpoint))>0
    jid=run.stage_job_id
    pipeline.advance(h.db,run);h.db.commit()
    assert run.stage_job_id==jid
    assert h.db.scalar(select(func.count()).select_from(ProcessingJob))==1

from test_jobs_postgresql import queue  # noqa: F401
from test_admin_concurrency import isolated_admin_engine  # noqa: F401
from test_evidence_postgresql import prepare as prepare_resume,mock
from test_evidence import output
from test_matching_postgresql import response
from app.models import Application,VacancyConfiguration,Document,ScreeningResult,ScreeningValidation
from app.schemas.matching import MatchingSnapshot
from app.services import application_context,matching,review,quality,candidate_discovery
from app.workers.process_jobs import Worker


def test_upload_graph_extract_match_and_atomic_checkpoint(queue,monkeypatch):
    # Keep this screening test independent of the separately tested discovery approval trigger.
    monkeypatch.setattr(discovery, 'on_approval', lambda *args: None)
    q=queue;case=prepare_resume(q,monkeypatch);q.settings.recruitment_automation_enabled=True
    monkeypatch.setattr(pipeline,'get_settings',lambda:q.settings)
    monkeypatch.setattr(matching,'get_settings',lambda:q.settings)
    monkeypatch.setattr(review,'get_settings',lambda:q.settings)
    monkeypatch.setattr(quality,'get_settings',lambda:q.settings)
    monkeypatch.setattr(candidate_discovery,'get_settings',lambda:q.settings)
    with q.sessions() as db:
        app=db.get(Application,case.app);config=db.get(VacancyConfiguration,case.config)
        application_context.pin(db,app,config,case.candidate,'first_resume')
        pipeline.on_upload(db,app,db.get(Document,case.document));db.commit()
        run=db.scalar(select(RecruitmentRun));jid=run.stage_job_id;rid=run.id
        assert job_store.get(db,jid).task_type=='resume.extract'
        pipeline.on_upload(db,app,db.get(Document,case.document));db.commit();assert run.stage_job_id==jid
    mock(monkeypatch,[output()]);worker=Worker(sessions=q.sessions);worker.register();assert worker.tick()
    # Drain the independent evidence-index job before supplying the matching model response.
    assert worker.tick()
    with q.sessions() as db:
        run=db.get(RecruitmentRun,rid);nextjob=job_store.get(db,run.stage_job_id)
        assert nextjob.task_type=='resume.match' and nextjob.id!=jid
        snapshot=MatchingSnapshot.model_validate(nextjob.payload)
    recommended={'category':'requirement_check','rationale':'Mandatory confirmation remains unknown.','strengths':[],'gaps':[],'human_review_required':True}
    mock(monkeypatch,[response(snapshot)]);assert worker.tick()
    mock(monkeypatch,[recommended]);assert worker.tick()
    # Quality validation finds a critical rating problem: one bounded matching rerun with its notes.
    with q.sessions() as db:assert job_store.get(db,db.get(RecruitmentRun,rid).stage_job_id).task_type=='resume.validate'
    criterion=snapshot.criteria[0].criterion_id
    mock(monkeypatch,[{'issues':[{'kind':'rating_inconsistency','severity':'critical','criterion_id':criterion,
        'summary':'Internship work was rated at the senior anchor.','citations':[]}]}]);assert worker.tick()
    with q.sessions() as db:
        rerun=job_store.get(db,db.get(RecruitmentRun,rid).stage_job_id)
        assert rerun.task_type=='resume.match' and rerun.payload['quality_feedback']==[f'rating_inconsistency (criterion {criterion}): Internship work was rated at the senior anchor.']
    mock(monkeypatch,[response(snapshot)]);assert worker.tick()
    mock(monkeypatch,[recommended]);assert worker.tick()
    with q.sessions() as db:
        last=job_store.get(db,db.get(RecruitmentRun,rid).stage_job_id)
        assert last.task_type=='resume.validate' and last.payload['round']==1 and not last.payload['allow_rerun']
    # Round 1 still critical: no further rerun, left for manual review.
    mock(monkeypatch,[{'issues':[{'kind':'rating_inconsistency','severity':'critical','criterion_id':criterion,
        'summary':'Still rated too high.','citations':[]}]}]);assert worker.tick()
    with q.sessions() as db:
        run=db.get(RecruitmentRun,rid);assert run.status=='ready'
        rows=list(db.scalars(select(ScreeningValidation).order_by(ScreeningValidation.id)))
        assert [(r.round,r.verdict,r.rerun_target) for r in rows]==[(0,'manual_review','matching'),(1,'manual_review',None)]
        assert db.scalar(select(func.count()).select_from(ScreeningResult))==2
        assert db.scalar(select(func.count()).select_from(GraphCheckpoint))>3
        count=db.scalar(select(func.count()).select_from(ProcessingJob))
        pipeline.advance(db,run);db.rollback()
        assert db.scalar(select(func.count()).select_from(ProcessingJob))==count

from app.services import vacancies,scorecards,questionnaires
from app.schemas.vacancy import RoleBriefInput
from app.schemas.scorecard import ApplyRequest
from app.schemas.questionnaire import PublishRequest
from test_vacancies import brief
from test_scorecards import output as scorecard_output

@pytest.mark.parametrize('with_rules',[False,True])
def test_vacancy_human_gates_then_question_publication(queue,monkeypatch,with_rules):
    q=queue;q.settings.recruitment_automation_enabled=True
    q.settings.llm_api_key=SecretStr('synthetic-key')
    for module in [pipeline,scorecards,questionnaires,drafting]:monkeypatch.setattr(module,'get_settings',lambda:q.settings)
    with q.sessions() as db:
        created=vacancies.create(db,RoleBriefInput(**brief()),q.user_id)
        vid=created['id'];cid=created['versions'][0]['id'];run=db.scalar(select(RecruitmentRun));rid=run.id
        assert run.status=='processing'
    proposal=scorecard_output()
    if with_rules:proposal['mandatory_rules']=[{'name':'Availability','requirement':'Accept full-time work.'}]
    mock(monkeypatch,[proposal]);worker=Worker(sessions=q.sessions);worker.register();assert worker.tick()
    with q.sessions() as db:
        run=db.get(RecruitmentRun,rid);assert run.status=='awaiting_scorecard_review'
        config=db.get(VacancyConfiguration,cid);auth=SimpleNamespace(user=job_store.user(db,q.user_id),roles=frozenset({'hr'}))
        scorecards.apply(db,auth,vid,cid,run.stage_job_id,ApplyRequest(revision=config.revision,review_confirmed=True))
        vacancies.approve(db,vacancies.scoped(db,vid,q.user_id),config,config.revision,q.user_id)
        assert run.status=='processing'
        rules=questionnaires.rules(db,cid)
    if with_rules:
        mock(monkeypatch,[{'questions':[{'rule_id':rules[0].rule_id,'question':'Can you accept full-time work?','combination':'all'}],'review_flags':[]}]);assert worker.tick()
        with q.sessions() as db:
            run=db.get(RecruitmentRun,rid);assert run.status=='awaiting_question_review'
            publication=questionnaires.store.by_job(db,run.stage_job_id)
            auth=SimpleNamespace(user=job_store.user(db,q.user_id),roles=frozenset({'hr'}))
            questionnaires.publish(db,auth,vid,cid,publication.id,PublishRequest(review_confirmed=True))
            assert run.status=='processing'
    monkeypatch.setattr(drafting, 'get_settings', lambda: q.settings)
    with q.sessions() as db:
        run=db.get(RecruitmentRun,rid)
        assert job_store.get(db,run.stage_job_id).task_type=='interview.generate'
        jid=run.stage_job_id
        pipeline.advance(db,run);db.commit()
        assert run.stage_job_id==jid
    questions=[{'question':f'How would you approach API scenario {i}?','topic':'APIs','purpose':'Explore approach.',
        'criterion_ids':[],'expected_indicators':['Explain a concrete approach.'],'follow_ups':[]} for i in range(5)]
    mock(monkeypatch,[{'questions':questions,'assumptions':[]}]);assert worker.tick()
    with q.sessions() as db:
        run=db.get(RecruitmentRun,rid);assert run.status=='awaiting_interview_review'
        config=db.get(VacancyConfiguration,cid)
        auth=SimpleNamespace(user=job_store.user(db,q.user_id),roles=frozenset({'hr'}))
        drafting.save_interviews(db,auth,vid,cid,run.stage_job_id,ReviewRequest(revision=config.revision,review_confirmed=True))
        assert run.status=='ready'

@pytest.mark.parametrize('research_salary',[False,True])
@pytest.mark.parametrize('with_rules',[False,True])
def test_complete_preparation_drafting_salary_interviews_and_human_gates(queue,monkeypatch,research_salary,with_rules):
    q=queue;vid,cid,revision=setup(q,monkeypatch)
    monkeypatch.setattr(pipeline,'enabled',lambda:True)
    for module in (pipeline,scorecards,questionnaires,salary):monkeypatch.setattr(module,'get_settings',lambda:q.settings)
    q.settings.tavily_api_key=SecretStr('synthetic')
    salary_options=dict(revision=revision,public_search_confirmed=True,experience_min=0,experience_max=2) if research_salary else None
    request=PreparationRequest(revision=revision,short_brief='Hire a junior backend engineer.',question_count=1,salary=salary_options)
    with q.sessions() as db:
        started=pipeline.start(db,auth(q,db),vid,cid,request);db.commit();rid=started['id']
        assert pipeline.start(db,auth(q,db),vid,cid,request)['id']==rid
        run=db.get(RecruitmentRun,rid);draft_job=run.stage_job_id
        assert job_store.get(db,draft_job).task_type=='vacancy.generate'
    model(monkeypatch,proposal());worker=Worker(sessions=q.sessions);worker.register();assert worker.tick()
    with q.sessions() as db:
        run=db.get(RecruitmentRun,rid);assert run.status=='awaiting_vacancy_review'
        assert db.scalar(select(func.count()).select_from(ProcessingJob))==1
        # No model may auto-apply the proposal; the human service owns this transition.
        drafting.apply(db,auth(q,db),vid,cid,draft_job,ReviewRequest(revision=revision,review_confirmed=True))
        run=db.get(RecruitmentRun,rid)
        assert job_store.get(db,run.stage_job_id).task_type==('salary.research' if research_salary else 'scorecard.generate')
    if research_salary:
        monkeypatch.setattr(AlibabaProvider,'request_tools',lambda self,snapshot,*args:tool_plan(snapshot))
        monkeypatch.setattr(TavilySearch,'search',lambda self,query,context:{'results':[{'url':row.url,'title':row.title,'content':row.excerpt} for row in source_rows()]})
        model(monkeypatch,interpretation().model_dump(mode='json'));assert worker.tick()
        with q.sessions() as db:
            run=db.get(RecruitmentRun,rid);assert run.status=='awaiting_salary_review'
            salary_job=run.stage_job_id;config=db.get(VacancyConfiguration,cid)
            salary.review(db,auth(q,db),vid,cid,salary_job,ResearchReview(revision=config.revision,action='apply',review_confirmed=True))
            assert job_store.get(db,run.stage_job_id).task_type=='scorecard.generate'
    scorecard=scorecard_output()
    if with_rules: scorecard['mandatory_rules']=[{'name':'Availability','requirement':'Accept full-time work.'}]
    model(monkeypatch,scorecard);assert worker.tick()
    with q.sessions() as db:
        run=db.get(RecruitmentRun,rid);assert run.status=='awaiting_scorecard_review'
        config=db.get(VacancyConfiguration,cid)
        scorecards.apply(db,auth(q,db),vid,cid,run.stage_job_id,ApplyRequest(revision=config.revision,review_confirmed=True))
        vacancies.approve(db,vacancies.scoped(db,vid,q.user_id),config,config.revision,q.user_id)
        assert job_store.get(db,run.stage_job_id).task_type==('questionnaire.generate' if with_rules else 'interview.generate')
        rules=questionnaires.rules(db,cid)
    if with_rules:
        model(monkeypatch,{'questions':[{'rule_id':rules[0].rule_id,'question':'Can you accept full-time work?','combination':'all'}],'review_flags':[]})
        assert worker.tick()
        with q.sessions() as db:
            run=db.get(RecruitmentRun,rid);assert run.status=='awaiting_question_review'
            publication=questionnaires.store.by_job(db,run.stage_job_id)
            questionnaires.publish(db,SimpleNamespace(user=job_store.user(db,q.user_id),roles=frozenset({'hr'})),vid,cid,publication.id,PublishRequest(review_confirmed=True))
            assert job_store.get(db,run.stage_job_id).task_type=='interview.generate'
    model(monkeypatch,{'questions':[{'question':'How would you test an API?', 'topic':'Testing','purpose':'Assess debugging approach','criterion_ids':[], 'expected_indicators':['Check normal and failure cases.'],'follow_ups':[]}],'assumptions':[]})
    assert worker.tick()
    with q.sessions() as db:
        run=db.get(RecruitmentRun,rid);assert run.status=='awaiting_interview_review'
        config=db.get(VacancyConfiguration,cid)
        drafting.save_interviews(db,auth(q,db),vid,cid,run.stage_job_id,ReviewRequest(revision=config.revision,review_confirmed=True))
        assert run.status=='ready'
        count=db.scalar(select(func.count()).select_from(ProcessingJob))
        pipeline.advance(db,run);db.commit()
        assert run.status=='ready' and db.scalar(select(func.count()).select_from(ProcessingJob))==count
        assert db.scalar(select(func.count()).select_from(GraphCheckpoint).where(GraphCheckpoint.run_id==rid))>5


def test_preparation_concurrent_start_and_conflicting_plan(queue,monkeypatch):
    q=queue;vid,cid,revision=setup(q,monkeypatch)
    monkeypatch.setattr(pipeline,'enabled',lambda:True)
    request=PreparationRequest(revision=revision,short_brief='Build the backend.')
    def start_once(_):
        with q.sessions() as db:
            result=pipeline.start(db,auth(q,db),vid,cid,request);db.commit();return result['id']
    with ThreadPoolExecutor(max_workers=3) as pool:
        assert len(set(pool.map(start_once,range(3))))==1
    with q.sessions() as db:
        assert db.scalar(select(func.count()).select_from(ProcessingJob))==1
        with pytest.raises(jobs.JobError):
            pipeline.start(db,auth(q,db),vid,cid,request.model_copy(update={'question_count':3}))


def test_manual_drafting_uses_auxiliary_graph_without_auto_applying(queue,monkeypatch):
    q=queue;vid,cid,revision=setup(q,monkeypatch)
    monkeypatch.setattr(pipeline,'enabled',lambda:True)
    with q.sessions() as db:
        job=drafting.enqueue(db,auth(q,db),vid,cid,'vacancy',DraftRequest(revision=revision,short_brief='Build backend'),'manual-graph-001')
        run=db.scalar(select(RecruitmentRun));rid=run.id
        assert run.kind=='auxiliary' and run.status=='processing'
    model(monkeypatch,proposal());worker=Worker(sessions=q.sessions);worker.register();assert worker.tick()
    with q.sessions() as db:
        run=db.get(RecruitmentRun,rid);assert run.status=='awaiting_vacancy_review'
        drafting.apply(db,auth(q,db),vid,cid,job['id'],ReviewRequest(revision=revision,review_confirmed=True))
        assert run.status=='ready'
        # The proposal is never auto-applied; once staff apply it, the complete brief queues exactly one scorecard.
        assert [(j.task_type,j.status) for j in db.scalars(select(ProcessingJob).order_by(ProcessingJob.id))]==[('vacancy.generate','succeeded'),('scorecard.generate','queued')]


def test_new_preparation_does_not_duplicate_pending_manual_work(queue,monkeypatch):
    q=queue;vid,cid,revision=setup(q,monkeypatch)
    # Older manual jobs may predate automatic graph enrollment.
    with q.sessions() as db:
        drafting.enqueue(db,auth(q,db),vid,cid,'vacancy',DraftRequest(revision=revision,short_brief='Build backend'),'pre-graph-001')
    monkeypatch.setattr(pipeline,'enabled',lambda:True)
    with q.sessions() as db:
        with pytest.raises(jobs.JobError):
            pipeline.start(db,auth(q,db),vid,cid,PreparationRequest(revision=revision,short_brief='Build backend'))
        db.rollback()
        assert db.scalar(select(func.count()).select_from(ProcessingJob))==1


def test_preparation_api_permissions_csrf_validation_and_replay(harness,monkeypatch):
    h=harness;vacancy,version,_=created(h)
    monkeypatch.setattr(pipeline,'enabled',lambda:True)
    monkeypatch.setattr(drafting,'get_settings',lambda:h.settings)
    h.settings.llm_api_key=SecretStr('synthetic')
    url=f"/staff/vacancies/{vacancy['id']}/pipeline-runs/configurations/{version['id']}/start"
    payload={'revision':version['revision'],'short_brief':'Build backend services.'}
    assert h.client.post(url,json=payload).status_code==403
    assert h.client.post(url,headers=headers(h,'bob'),json=payload).status_code==403
    assert h.client.post(url,headers=headers(h,'manager'),json=payload).status_code==404
    head=headers(h)
    assert h.client.post(url,headers=head,json={**payload,'candidate_user_id':1}).status_code==422
    assert h.client.post(url,headers=head,json={**payload,'salary':{'revision':version['revision'],'public_search_confirmed':False,'experience_min':0,'experience_max':2}}).status_code==422
    result=h.client.post(url,headers=head,json=payload)
    assert result.status_code==202,result.text
    assert result.json()['automated_preparation']
    replay=h.client.post(url,headers=head,json=payload)
    assert replay.status_code==202 and replay.json()['id']==result.json()['id']
    assert h.db.scalar(select(func.count()).select_from(ProcessingJob))==1


def test_human_apply_while_automation_paused_records_gate_without_queuing(queue,monkeypatch):
    q=queue;vid,cid,revision=setup(q,monkeypatch)
    monkeypatch.setattr(pipeline,'enabled',lambda:True)
    monkeypatch.setattr(scorecards,'get_settings',lambda:q.settings)
    with q.sessions() as db:
        result=pipeline.start(db,auth(q,db),vid,cid,PreparationRequest(revision=revision,short_brief='Build backend'));db.commit();rid=result['id']
    model(monkeypatch,proposal());worker=Worker(sessions=q.sessions);worker.register();assert worker.tick()
    monkeypatch.setattr(pipeline,'enabled',lambda:False)
    with q.sessions() as db:
        run=db.get(RecruitmentRun,rid)
        drafting.apply(db,auth(q,db),vid,cid,run.stage_job_id,ReviewRequest(revision=revision,review_confirmed=True))
        assert run.state['draft_applied'] and run.status=='blocked'
        assert db.scalar(select(func.count()).select_from(ProcessingJob))==1
    monkeypatch.setattr(pipeline,'enabled',lambda:True)
    with q.sessions() as db:
        run=db.get(RecruitmentRun,rid);pipeline.advance(db,run);db.commit()
        assert run.status=='processing' and job_store.get(db,run.stage_job_id).task_type=='scorecard.generate'


def test_failed_drafting_resume_creates_one_new_stage_and_preserves_failed_job(queue,monkeypatch):
    q=queue;vid,cid,revision=setup(q,monkeypatch)
    monkeypatch.setattr(pipeline,'enabled',lambda:True)
    with q.sessions() as db:
        result=pipeline.start(db,auth(q,db),vid,cid,PreparationRequest(revision=revision,short_brief='Build backend'));db.commit()
        rid=result['id'];old=result['job_id']
    model(monkeypatch,{})  # Both bounded responses fail, without a live provider call.
    worker=Worker(sessions=q.sessions);worker.register();assert worker.tick()
    with q.sessions() as db:
        assert job_store.get(db,old).status=='failed'
        identity=SimpleNamespace(user=job_store.user(db,q.user_id),roles=frozenset({'hr'}))
        first=resume(vid,rid,identity,db);second=resume(vid,rid,identity,db)
        assert first['job_id']==second['job_id'] and first['job_id']!=old
        assert db.scalar(select(func.count()).select_from(ProcessingJob))==2
        assert job_store.get(db,old).status=='failed'


def test_unrelated_manual_stage_cannot_bypass_pending_proposal_review(queue,monkeypatch):
    q=queue;vid,cid,revision=setup(q,monkeypatch)
    monkeypatch.setattr(pipeline,'enabled',lambda:True)
    with q.sessions() as db:
        pipeline.start(db,auth(q,db),vid,cid,PreparationRequest(revision=revision,short_brief='Build backend'));db.commit()
    model(monkeypatch,proposal());worker=Worker(sessions=q.sessions);worker.register();assert worker.tick()
    with q.sessions() as db:
        with pytest.raises(jobs.JobError):pipeline.guard_manual(db,cid,stage='scorecard')
        with pytest.raises(jobs.JobError):pipeline.guard_manual(db,cid,stage='salary')
        assert db.scalar(select(func.count()).select_from(ProcessingJob))==1


@pytest.mark.parametrize("options,route", [(None, "interview"), ({}, "interview"),
    ({"draft_interviews": True}, "interview"), ({"draft_interviews": False}, "waiting")])
def test_interviews_default_to_automatic_unless_explicitly_disabled(options, route):
    run = SimpleNamespace(state={} if options is None else {"options": options})
    assert pipeline.after_questions(None, run, None)["route"] == route


def test_manual_vacancy_interview_dispatch_uses_default_count(monkeypatch):
    run = SimpleNamespace(id=1, vacancy_id=2, configuration_id=3, state={}, stage_job_id=None)
    monkeypatch.setattr(pipeline, "actor", lambda db, value: "staff")
    monkeypatch.setattr(pipeline.vacancy_store, "configuration", lambda *args: SimpleNamespace(id=3, revision=4))
    def enqueue(db, auth, vacancy_id, configuration_id, kind, request, key, *, commit):
        assert (auth, vacancy_id, configuration_id, kind) == ("staff", 2, 3, "interview")
        assert request.question_count == 5 and request.revision == 4
        assert commit is False
        return {"id": 10}
    monkeypatch.setattr(drafting, "enqueue", enqueue)
    result = pipeline.dispatch(None, run, "interview", {})
    assert result["status"] == "processing"
    assert run.stage_job_id == run.state["interview_job_id"] == 10


@pytest.mark.parametrize("publish_first", [False, True])
def test_approved_questions_run_on_two_workers_before_either_review(queue, monkeypatch, publish_first):
    """Both model calls overlap; review order cannot lose or regenerate a sibling."""
    import json
    from threading import Barrier
    q = queue
    q.settings.recruitment_automation_enabled = True
    q.settings.llm_api_key = SecretStr('synthetic-key')
    for module in [pipeline, scorecards, questionnaires, drafting]:
        monkeypatch.setattr(module, 'get_settings', lambda: q.settings)
    with q.sessions() as db:
        created = vacancies.create(db, RoleBriefInput(**brief()), q.user_id)
        vid, cid = created['id'], created['versions'][0]['id']
        rid = db.scalar(select(RecruitmentRun.id))
    proposal = scorecard_output()
    proposal['mandatory_rules'] = [{'name': 'Availability', 'requirement': 'Accept full-time work.'}]
    mock(monkeypatch, [proposal])
    first = Worker(sessions=q.sessions)
    first.register()
    assert first.tick()
    with q.sessions() as db:
        run = db.get(RecruitmentRun, rid)
        config = db.get(VacancyConfiguration, cid)
        scorecards.apply(db, auth(q, db), vid, cid, run.stage_job_id,
            ApplyRequest(revision=config.revision, review_confirmed=True))
        vacancies.approve(db, vacancies.scoped(db, vid, q.user_id), config, config.revision, q.user_id)
        interview_id, question_id = run.state['interview_job_id'], run.state['questions_job_id']
        assert interview_id != question_id
        assert job_store.get(db, interview_id).status == job_store.get(db, question_id).status == 'queued'
        assert job_store.get(db, interview_id).payload['question_count'] == 5
        count = db.scalar(select(func.count()).select_from(ProcessingJob))
        pipeline.on_approval(db, vacancies.scoped(db, vid, q.user_id), config, q.user_id)
        pipeline.advance(db, run)
        db.commit()
        assert db.scalar(select(func.count()).select_from(ProcessingJob)) == count
        rule_id = questionnaires.rules(db, cid)[0].rule_id
    overlap = Barrier(2)
    def generate(self, snapshot, messages, context):
        assert snapshot.configuration_id == cid
        overlap.wait(timeout=10)
        if getattr(snapshot, 'kind', None) == 'interview':
            return json.dumps({'questions': [{'question': f'How would you approach API scenario {i}?',
                'topic': 'APIs', 'purpose': 'Explore approach.', 'criterion_ids': [],
                'expected_indicators': ['Explain a concrete approach.'], 'follow_ups': []} for i in range(5)],
                'assumptions': []})
        return json.dumps({'questions': [{'rule_id': rule_id, 'question': 'Can you accept full-time work?',
            'combination': 'all'}], 'review_flags': []})
    monkeypatch.setattr(AlibabaProvider, 'generate', generate)
    second = Worker(sessions=q.sessions)
    second.register()
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert all(pool.map(lambda worker: worker.tick(), [first, second]))
    with q.sessions() as db:
        run = db.get(RecruitmentRun, rid)
        assert job_store.get(db, interview_id).status == job_store.get(db, question_id).status == 'succeeded'
        assert run.status == 'awaiting_question_review'
        config = db.get(VacancyConfiguration, cid)
        def publish():
            publication = questionnaires.store.by_job(db, question_id)
            questionnaires.publish(db, SimpleNamespace(user=job_store.user(db, q.user_id), roles=frozenset({'hr'})),
                vid, cid, publication.id, PublishRequest(review_confirmed=True))
        def save():
            drafting.save_interviews(db, auth(q, db), vid, cid, interview_id,
                ReviewRequest(revision=config.revision, review_confirmed=True))
        if publish_first:
            publish()
            assert run.status == 'awaiting_interview_review'
            save()
        else:
            save()
            assert run.status == 'awaiting_question_review'
            publish()
        assert run.status == 'ready'
        assert db.scalar(select(func.count()).select_from(ProcessingJob)) == count


@pytest.mark.parametrize("status,expected", [("queued", "processing"), ("running", "processing"),
    ("failed", "failed"), ("succeeded", "awaiting_interview_review")])
def test_interview_branch_status_is_not_assumed_ready(monkeypatch, status, expected):
    run = SimpleNamespace(state={'interview_job_id': 12})
    job = SimpleNamespace(status=status, failure_code='provider_request')
    monkeypatch.setattr(job_store, 'get', lambda *args: job)
    monkeypatch.setattr(drafting, 'current', lambda *args: True)
    monkeypatch.setattr(drafting.store, 'question_set', lambda *args: None)
    assert pipeline.after_questions(None, run, None)['status'] == expected
