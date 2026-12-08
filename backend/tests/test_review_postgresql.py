"""Mocked providers through PostgreSQL worker, accounting and recovery."""
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
import pytest
from sqlalchemy import select,func
from test_jobs_postgresql import queue  # noqa: F401
from test_admin_concurrency import isolated_admin_engine  # noqa: F401
from test_matching_postgresql import prepare,submit as submit_matching,response
from test_evidence_postgresql import mock,claim,context
from app.agents import recommendation
from app.agents.model_client import ProviderError,AlibabaProvider
from app.crud import jobs as store,review as review_store,documents as document_store
from app.models import ScreeningResult,ScreeningRecommendation,LLMCall,RecruitmentRun,Application,Document,ProcessingJob
from app.schemas.matching import MatchingSnapshot
from app.schemas.review import RecommendationRequest,RecommendationSnapshot,DecisionRequest
from app.services import jobs,review,recruitment_pipeline as pipeline
from app.workers.process_jobs import Worker


def prepare_review(q,monkeypatch):
    case=prepare(q,monkeypatch);monkeypatch.setattr(review,'get_settings',lambda:q.settings)
    jid=submit_matching(q,case)
    with q.sessions() as db:snapshot=MatchingSnapshot.model_validate(store.get(db,jid).payload)
    mock(monkeypatch,[response(snapshot)])
    worker=Worker(sessions=q.sessions);worker.register();assert worker.tick()
    with q.sessions() as db:case.result=db.scalar(select(ScreeningResult).where(ScreeningResult.job_id==jid)).id
    return case


def submit(q,case,key='recommendation-request-001'):
    with q.sessions() as db:
        return review.enqueue(db,SimpleNamespace(user=store.user(db,q.user_id)),case.app,RecommendationRequest(screening_result_id=case.result),key)['id']


def result():return {'category':'requirement_check','rationale':'Candidate confirmation is unknown.','strengths':[],'gaps':[],'human_review_required':True}


def test_concurrent_enqueue_worker_repairs_and_usage(queue,monkeypatch):
    q=queue;case=prepare_review(q,monkeypatch)
    with ThreadPoolExecutor(max_workers=4) as pool:ids=list(pool.map(lambda _:submit(q,case),range(4)))
    assert len(set(ids))==1
    assert submit(q,case,'different-review-key')==ids[0]
    mock(monkeypatch,[{},result()]);worker=Worker(sessions=q.sessions);worker.register();assert worker.tick()
    with q.sessions() as db:
        assert store.get(db,ids[0]).status=='succeeded'
        calls=list(db.scalars(select(LLMCall).where(LLMCall.job_id==ids[0]).order_by(LLMCall.id)))
        assert [c.call_purpose for c in calls]==['recommendation','repair']
        assert [c.validation_status for c in calls]==['failed','passed']
        assert calls[1].parent_call_id==calls[0].id and sum(c.total_tokens for c in calls)==250
        assert db.scalar(select(func.count()).select_from(ScreeningRecommendation))==1
        auth=SimpleNamespace(user=store.user(db,q.user_id))
        with pytest.raises(jobs.JobError):review.enqueue(db,auth,case.app,RecommendationRequest(screening_result_id=999999),'recommendation-request-001')


def test_atomic_completion_and_outdated_document(queue,monkeypatch):
    q=queue;case=prepare_review(q,monkeypatch);jid=submit(q,case);lease=claim(q,jid)
    snapshot=RecommendationSnapshot.model_validate(lease.payload)
    mock(monkeypatch,[result()]);data=recommendation.run(context(q,lease),snapshot)
    with q.sessions() as db:
        assert jobs.complete(db,lease,data);db.rollback()
    with q.sessions() as db:
        assert review_store.by_job(db,jid) is None and store.result(db,jid) is None
        assert db.scalar(select(func.count()).select_from(LLMCall).where(LLMCall.job_id==jid))==1
        document_store.add(db,case.app,case.config,case.candidate,'replacement.pdf','pdf','application/pdf',b'unused in test',{'text':'new','status':'extracted','truncated':False});db.commit()
        assert jobs.complete(db,lease,data);db.commit()
        auth=SimpleNamespace(user=store.user(db,q.user_id));detail=review.view(db,auth,case.app)
        assert detail['category']=='processing_issue' and detail['outdated']
        assert not jobs.complete(db,lease,data)
    technical=submit(q,case,'technical-review-key');worker=Worker(sessions=q.sessions);worker.register()
    def forbidden(*args,**kwargs):raise AssertionError('Technical inputs must not trigger LLM')
    monkeypatch.setattr(AlibabaProvider,'generate',forbidden);assert worker.tick()
    with q.sessions() as db:
        assert store.get(db,technical).status=='succeeded'
        assert review_store.by_job(db,technical).category=='processing_issue'
        assert db.scalar(select(func.count()).select_from(LLMCall).where(LLMCall.job_id==technical))==0
        auth=SimpleNamespace(user=store.user(db,q.user_id));detail=review.view(db,auth,case.app)
        saved=review.decide(db,auth,case.app,DecisionRequest(review_context=detail['review_context'],recommendation_id=None,outcome='hold',remark='Technical processing needs correction before further review.',confirmed=True),'technical-human-decision')
        assert saved['decisions'][0]['outcome']=='hold' and not saved['decisions'][0]['inputs_changed']


def test_recommendation_retry_keeps_matching_result(queue,monkeypatch):
    q=queue;case=prepare_review(q,monkeypatch);q.settings.recruitment_automation_enabled=True
    monkeypatch.setattr(pipeline,'get_settings',lambda:q.settings)
    with q.sessions() as db:
        app=db.get(Application,case.app);pipeline.on_upload(db,app,db.get(Document,case.document));db.commit()
        run=db.scalar(select(RecruitmentRun));rid=run.id
        snap=MatchingSnapshot.model_validate(store.get(db,run.stage_job_id).payload)
    mock(monkeypatch,[response(snap)]);worker=Worker(sessions=q.sessions);worker.register();assert worker.tick()
    mock(monkeypatch,[ProviderError('provider_request')]);assert worker.tick()
    with q.sessions() as db:
        run=db.get(RecruitmentRun,rid);failed=store.get(db,run.stage_job_id)
        assert failed.task_type=='resume.recommend' and failed.status=='failed'
        count=db.scalar(select(func.count()).select_from(ProcessingJob).where(ProcessingJob.task_type=='resume.match'))
        pinned=run.state['screening_result_id'];run.stage_job_id=None;run.state={**run.state,'generation':run.state.get('generation',0)+1}
        pipeline.advance(db,run);db.commit()
        assert store.get(db,run.stage_job_id).task_type=='resume.recommend'
        assert run.stage_job_id!=failed.id, {'state':run.state,'stage':run.stage_job_id,'failed':failed.id}
        assert store.get(db,run.stage_job_id).status=='queued'
        assert store.get(db,run.stage_job_id).payload['screening_result_id']==pinned
        assert db.scalar(select(func.count()).select_from(ProcessingJob).where(ProcessingJob.task_type=='resume.match'))==count
    from app.services import quality
    monkeypatch.setattr(quality,'get_settings',lambda:q.settings)
    mock(monkeypatch,[result()]);assert worker.tick()
    with q.sessions() as db:assert store.get(db,db.get(RecruitmentRun,rid).stage_job_id).task_type=='resume.validate'
    mock(monkeypatch,[{'issues':[]}]);assert worker.tick()
    with q.sessions() as db:assert db.get(RecruitmentRun,rid).status=='ready'
