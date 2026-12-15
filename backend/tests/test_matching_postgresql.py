"""Real PostgreSQL worker recovery, accounting and atomic screening persistence."""
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from datetime import timedelta
import json
import time
import pytest
from sqlalchemy import select,func,text
from sqlalchemy.exc import IntegrityError
from test_jobs_postgresql import queue  # noqa: F401
from test_admin_concurrency import isolated_admin_engine  # noqa: F401
from test_evidence_postgresql import prepare as prepare_resume,mock,submit as extract,claim,context
from test_evidence import output as evidence_output
from test_documents import text_pdf
from app.agents import matching as agent
from app.agents.model_client import ProviderError
from app.crud import jobs as store,documents as document_store,evidence as evidence_store
from app.models import Application,VacancyConfiguration,ScreeningResult,JobResult,LLMCall,AuditEvent,ProcessingJob
from app.schemas.matching import MatchingRequest,MatchingSnapshot
from app.services import matching,jobs,application_context
from app.workers.process_jobs import Worker
from job_helpers import skip_indexing


def prepare(q,monkeypatch):
    case=prepare_resume(q,monkeypatch)
    monkeypatch.setattr(matching,'get_settings',lambda:q.settings)
    with q.sessions() as db:
        app=db.get(Application,case.app);config=db.get(VacancyConfiguration,case.config)
        application_context.pin(db,app,config,case.candidate,'first_resume');db.commit()
    identifier=extract(q,case)
    mock(monkeypatch,[evidence_output()])
    worker=Worker(sessions=q.sessions);worker.register();assert worker.tick()
    with q.sessions() as db:
        case.extraction=evidence_store.runs(db,case.document)[0].id
        skip_indexing(db);db.commit()
    return case


def submit(q,case,key='matching-test-001'):
    with q.sessions() as db:
        auth=SimpleNamespace(user=store.user(db,q.user_id))
        return matching.enqueue(db,auth,case.app,case.document,MatchingRequest(extraction_id=case.extraction),key)['id']


def response(snapshot,zero=False):
    return {'criteria':[{'criterion_id':c.criterion_id,'state':'assessed',
        'rating':0 if zero else 3,'explanation':'No supporting evidence was found in the resume.' if zero else 'The cited Python work supports this anchor.',
        'citations':[] if zero else [{'evidence_id':snapshot.evidence[0].evidence_id,'source_id':snapshot.sources[0].source_id,'quote':'Python developer'}]}
        for c in snapshot.criteria]}


def test_worker_single_call_accounting_zero_and_final(queue,monkeypatch):
    q=queue;case=prepare(q,monkeypatch);jid=submit(q,case)
    with q.sessions() as db:snap=MatchingSnapshot.model_validate(store.get(db,jid).payload)
    mock(monkeypatch,[response(snap,True)])
    worker=Worker(sessions=q.sessions);worker.register();assert worker.tick()
    with q.sessions() as db:
        job=store.get(db,jid);assert job.status=='succeeded',job.failure_code
        result=db.scalar(select(ScreeningResult).where(ScreeningResult.job_id==jid))
        assert result.calculation['status']=='complete' and result.calculation['final_total']=='0.00'
        config=db.get(VacancyConfiguration,case.config)
        assert snap.seniority==(config.seniority or '') and snap.min_experience_years==config.min_experience_years
        calls=list(db.scalars(select(LLMCall).where(LLMCall.job_id==jid).order_by(LLMCall.id)))
        assert [c.call_purpose for c in calls]==['matching']
        assert [c.validation_status for c in calls]==['passed']
        assert calls[0].parent_call_id is None and sum(c.total_tokens for c in calls)==125
        assert all(c.agent_name=='matching' for c in calls)
        assert db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.action=='resume.matching_saved'))==1
        assert result.document_id==case.document and result.configuration_id==case.config
        assert document_store.content(db,case.document)==text_pdf()
        assert [c.name for c in snap.criteria]==[c['name'] for c in result.calculation['criteria']]
    assert submit(q,case)==jid
    second=submit(q,case,'matching-final-002');mock(monkeypatch,[response(snap)])
    assert worker.tick()
    with q.sessions() as db:
        row=db.scalar(select(ScreeningResult).where(ScreeningResult.job_id==second))
        assert row.calculation['final_total']=='75.00' and row.calculation['unresolved_weight']=='0.00'
        with pytest.raises(ValueError):row.calculation={};db.flush()
        db.rollback()
    newer=extract(q,case,'newer-evidence-run')
    mock(monkeypatch,[evidence_output()]);assert worker.tick()
    with q.sessions() as db:
        auth=SimpleNamespace(user=store.user(db,q.user_id))
        history=matching.history(db,auth,case.app,case.document)
        assert all(r['superseded'] for r in history['items'])
        assert all(r['extraction_id']==case.extraction for r in history['items'])
        assert store.get(db,newer).status=='succeeded'


def test_concurrent_enqueue_and_payload_conflict(queue,monkeypatch):
    q=queue;case=prepare(q,monkeypatch)
    with ThreadPoolExecutor(max_workers=4) as pool:
        ids=list(pool.map(lambda _:submit(q,case),range(4)))
    assert len(set(ids))==1
    with q.sessions() as db:
        auth=SimpleNamespace(user=store.user(db,q.user_id))
        with pytest.raises(jobs.JobError,match='different request'):
            matching.enqueue(db,auth,case.app,case.document,MatchingRequest(extraction_id=999999),'matching-test-001')
        assert db.scalar(select(func.count()).select_from(ProcessingJob).where(ProcessingJob.task_type=='resume.match'))==1


def test_atomic_completion_superseded_and_stale_lease(queue,monkeypatch):
    q=queue;case=prepare(q,monkeypatch);jid=submit(q,case);lease=claim(q,jid)
    snap=MatchingSnapshot.model_validate(lease.payload)
    mock(monkeypatch,[response(snap)])
    data=agent.run(context(q,lease),snap)
    with q.sessions() as db:
        # Simulate a crash after completion work but before commit.
        assert jobs.complete(db,lease,data);db.rollback()
    with q.sessions() as db:
        assert db.scalar(select(func.count()).select_from(ScreeningResult))==0
        assert store.result(db,jid) is None
        app=db.get(Application,case.app)
        document_store.add(db,app.id,case.config,case.candidate,'new.pdf','pdf','application/pdf',text_pdf(),{'text':'New','status':'extracted','truncated':False})
        db.commit()
    with q.sessions() as db:
        assert jobs.complete(db,lease,data);db.commit()
    with q.sessions() as db:
        row=db.scalar(select(ScreeningResult).where(ScreeningResult.job_id==jid))
        assert row.superseded_at_completion
        assert not jobs.complete(db,lease,data)
        assert db.scalar(select(func.count()).select_from(ScreeningResult))==1
        assert db.scalar(select(func.count()).select_from(JobResult).where(JobResult.job_id==jid))==1


def test_expired_attempt_cannot_save_and_recovery_is_unique(queue,monkeypatch):
    q=queue;case=prepare(q,monkeypatch);jid=submit(q,case);old=claim(q,jid)
    snap=MatchingSnapshot.model_validate(old.payload)
    with q.sessions() as db:
        job=store.get(db,jid);job.lease_expires_at=store.clock(db)-timedelta(seconds=1);db.commit()
    with q.sessions() as db:
        assert not jobs.complete(db,old,{'output':response(snap),'model_calls':1})
        jobs.recover(db);db.commit()
    with q.sessions() as db:
        job=store.get(db,jid);job.available_at=store.clock(db)-timedelta(seconds=1);db.commit()
    mock(monkeypatch,[response(snap)])
    worker=Worker(sessions=q.sessions);worker.register();assert worker.tick()
    with q.sessions() as db:
        assert store.get(db,jid).status=='succeeded'
        assert db.scalar(select(func.count()).select_from(ScreeningResult))==1


def test_provider_failure_retries_and_invalid_output_saves_nothing(queue,monkeypatch):
    q=queue;case=prepare(q,monkeypatch);jid=submit(q,case)
    mock(monkeypatch,[ProviderError('provider_temporary',retry=True)])
    worker=Worker(sessions=q.sessions);worker.register();assert worker.tick()
    with q.sessions() as db:
        job=store.get(db,jid);assert job.status=='queued' and job.attempts==1
        job.available_at=store.clock(db)-timedelta(seconds=1);db.commit()
    mock(monkeypatch,[{},{}]);assert worker.tick()
    with q.sessions() as db:
        assert store.get(db,jid).status=='failed'
        assert db.scalar(select(func.count()).select_from(ScreeningResult))==0
        assert store.result(db,jid) is None
