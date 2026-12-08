"""Real PG jobs/leases/atomic persistence and call records; provider responses are mocked."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import timedelta
import json
from types import SimpleNamespace
import time
import pytest
from pydantic import SecretStr
from sqlalchemy import select,func
from test_jobs_postgresql import queue  # noqa: F401
from test_admin_concurrency import isolated_admin_engine  # noqa: F401
from test_vacancies import seed_scorecard,brief
from test_evidence import output,scanned
from test_documents import text_pdf,pdf
from app.agents import evidence_extraction,model_client,resume_ocr
from app.crud import jobs as store,documents as document_store
from app.models import Application,User,VacancyConfiguration,Document,JobResult,EvidenceExtraction,EvidenceSource,CandidateEvidence,LLMCall,AuditEvent
from app.schemas.evidence import ExtractionSnapshot
from app.schemas.vacancy import RoleBriefInput
from app.services import evidence,documents,jobs,vacancies
from app.services.llm_calls import Recorder
from app.workers.process_jobs import Worker
from app.workers.handlers import LeaseLost
from app.schemas.evidence import ParsedDocument

def prepare(q,monkeypatch,data=None):
    q.settings.dashscope_api_key=SecretStr('synthetic-key')
    q.settings.demo_jobs_enabled=False
    q.settings.resume_vision_enabled=True
    for module in [evidence,documents,model_client]:monkeypatch.setattr(module,'get_settings',lambda:q.settings)
    with q.sessions() as db:
        vacancy=vacancies.create(db,RoleBriefInput(**brief()),q.user_id)
        vid=vacancy['id'];cid=vacancy['versions'][0]['id']
        seed_scorecard(db,vid,cid,q.user_id)
        config=db.get(VacancyConfiguration,cid)
        vacancies.approve(db,vacancies.scoped(db,vid,q.user_id),config,config.revision,q.user_id)
        candidate=User(email='extract-candidate@example.com',password_hash='unused')
        db.add(candidate);db.flush()
        application=Application(candidate_user_id=candidate.id,vacancy_id=vid)
        db.add(application);db.flush()
        doc=document_store.add(db,application.id,cid,candidate.id,'resume.pdf','pdf','application/pdf',data or text_pdf(),{'text':'Original preview','status':'extracted','truncated':False})
        db.commit()
        return SimpleNamespace(app=application.id,document=doc.id,candidate=candidate.id,vacancy=vid,config=cid)

def submit(q,case,key='extraction-request-001'):
    with q.sessions() as db:
        return evidence.enqueue(db,SimpleNamespace(user=store.user(db,q.user_id)),case.app,case.document,key)['id']

def mock(monkeypatch,responses):
    results=iter(responses)
    def generate(self,snapshot,messages,context):
        result=next(results)
        context.record_response({'id':'safe-request','model':snapshot.model,'usage':{'prompt_tokens':100,'completion_tokens':25,'total_tokens':125}})
        if isinstance(result,Exception):raise result
        return json.dumps(result)
    monkeypatch.setattr(model_client.AlibabaProvider,'generate',generate)

def test_worker_sources_and_single_call_usage_and_originals(queue,monkeypatch):
    q=queue;case=prepare(q,monkeypatch);identifier=submit(q,case)
    mock(monkeypatch,[output()])
    worker=Worker(sessions=q.sessions);worker.register();assert worker.tick()
    with q.sessions() as db:
        job=store.get(db,identifier);assert job.status=='succeeded',job.failure_code
        assert db.scalar(select(func.count()).select_from(EvidenceExtraction))==1
        assert db.scalar(select(func.count()).select_from(CandidateEvidence))==1
        sources=list(db.scalars(select(EvidenceSource)))
        assert len(sources)==1 and sources[0].page==1
        calls=list(db.scalars(select(LLMCall).order_by(LLMCall.id)))
        assert [c.validation_status for c in calls]==['passed']
        assert [c.call_purpose for c in calls]==['extraction']
        assert len(calls)==1 and calls[0].parent_call_id is None and sum(c.total_tokens for c in calls)==125
        assert all(c.agent_name=='evidence_extraction' for c in calls)
        assert document_store.content(db,case.document)==text_pdf()
        assert document_store.text(db,case.document)=='Original preview'
        view=documents.text_view(db,case.app,case.document,case.candidate)
        assert 'Python' in view['extracted_text'] and view['text_origin']=='processed_sources'
        assert db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.action=='resume.evidence_saved'))==1
        with pytest.raises(ValueError):
            sources[0].text='changed';db.flush()
        db.rollback()

def claim(q,identifier):
    with q.sessions() as db:
        worker=store.register_worker(db,'evidence-test');db.commit()
        lease=jobs.claim(db,worker.id);db.commit()
        assert lease.job_id==identifier
        return lease

def context(q,lease):
    return SimpleNamespace(check=lambda:None,deadline=time.monotonic()+15,data_sessions=q.sessions,llm_recorder=Recorder(q.sessions,lease))

def test_atomic_rollback_stale_lease_and_single_saved_result(queue,monkeypatch):
    # This test checks rollback/concurrent completion; separate tests explicitly expire leases.
    queue.settings.worker_lease_seconds=30
    q=queue;case=prepare(q,monkeypatch);identifier=submit(q,case);lease=claim(q,identifier)
    mock(monkeypatch,[output()])
    data=evidence.process(context(q,lease),ExtractionSnapshot.model_validate(lease.payload))
    with pytest.raises(RuntimeError),q.sessions() as db:
        assert jobs.complete(db,lease,data)
        raise RuntimeError('simulated crash before commit')
    with q.sessions() as db:
        assert db.scalar(select(func.count()).select_from(EvidenceExtraction))==0
        assert db.scalar(select(func.count()).select_from(JobResult))==0
        assert db.scalar(select(func.count()).select_from(LLMCall))==1
    # Complete the same attempt concurrently: one fence wins; saved evidence/result remain unique.
    def complete(_):
        with q.sessions() as db:
            done=jobs.complete(db,lease,data);db.commit();return done
    with ThreadPoolExecutor(max_workers=2) as pool:assert sorted(pool.map(complete,range(2)))==[False,True]
    with q.sessions() as db:
        assert db.scalar(select(func.count()).select_from(EvidenceExtraction))==1
        assert db.scalar(select(func.count()).select_from(JobResult))==1


def test_document_replaced_during_extraction_flags_superseded(queue,monkeypatch):
    q=queue;case=prepare(q,monkeypatch);identifier=submit(q,case);lease=claim(q,identifier)
    mock(monkeypatch,[output()]);data=evidence.process(context(q,lease),ExtractionSnapshot.model_validate(lease.payload))
    with q.sessions() as db:
        document_store.add(db,case.app,case.config,case.candidate,'new.pdf','pdf','application/pdf',pdf(),{'text':None,'status':'needs_ocr','truncated':False});db.commit()
        assert jobs.complete(db,lease,data);db.commit()
        run=db.scalar(select(EvidenceExtraction));assert run.superseded_at_completion
        auth=SimpleNamespace(user=store.user(db,q.user_id))
        assert evidence.evidence(db,auth,case.app,case.document)['superseded']
        with pytest.raises(jobs.JobError):evidence.enqueue(db,auth,case.app,case.document,'new-stale-key-001')

@pytest.mark.parametrize('kind',['disabled','unreadable','valid','limit','provider'])
def test_scans_never_silently_succeed(queue,monkeypatch,kind):
    q=queue;case=prepare(q,monkeypatch,scanned())
    if kind=='disabled':q.settings.resume_vision_enabled=False
    if kind=='limit':q.settings.resume_ocr_max_pages=1
    identifier=submit(q,case)
    if kind=='limit':
        monkeypatch.setattr(evidence,'parse_original',lambda *a:ParsedDocument(segments=[],empty_pages=[1,2],status='needs_ocr'))
    responses=[{'readable':kind!='unreadable','text':'Python developer' if kind!='unreadable' else None},output()]
    if kind=='provider':responses=[model_client.ProviderError('provider_request')]
    mock(monkeypatch,responses)
    worker=Worker(sessions=q.sessions);worker.register();assert worker.tick()
    with q.sessions() as db:
        job=store.get(db,identifier)
        assert job.status==('succeeded' if kind=='valid' else 'failed'),job.failure_code
        assert db.scalar(select(func.count()).select_from(EvidenceExtraction))==(1 if kind=='valid' else 0)
        if kind=='valid':
            assert db.scalar(select(EvidenceSource.method))=='vision_ocr'
            calls=list(db.scalars(select(LLMCall).order_by(LLMCall.id)))
            assert [c.agent_name for c in calls]==['resume_ocr','evidence_extraction']
            assert calls[0].agent_name=='resume_ocr'


def test_concurrent_enqueue_payload_conflict_and_lease_recovery(queue,monkeypatch):
    q=queue;case=prepare(q,monkeypatch)
    with ThreadPoolExecutor(max_workers=3) as pool:identifiers=list(pool.map(lambda _:submit(q,case),range(3)))
    assert len(set(identifiers))==1
    identifier=identifiers[0];old=claim(q,identifier)
    # Lost worker's calls are retained, but evidence cannot be committed by its expired lease.
    mock(monkeypatch,[output(),output()]);data=evidence.process(context(q,old),ExtractionSnapshot.model_validate(old.payload))
    with q.sessions() as db:
        job=store.get(db,identifier);job.lease_expires_at=store.clock(db)-timedelta(seconds=1);db.commit()
        assert not jobs.complete(db,old,data)
        jobs.recover(db);job.available_at=store.clock(db)-timedelta(seconds=1);db.commit()
    new=claim(q,identifier)
    assert new.attempt==2
    data=evidence.process(context(q,new),ExtractionSnapshot.model_validate(new.payload))
    with q.sessions() as db:
        assert not jobs.complete(db,old,data)
        assert jobs.complete(db,new,data);db.commit()
        assert db.scalar(select(func.count()).select_from(EvidenceExtraction))==1
        assert db.scalar(select(func.count()).select_from(LLMCall))==2


def test_call_usage_retained_after_expired_lease(queue,monkeypatch):
    q=queue;case=prepare(q,monkeypatch);identifier=submit(q,case);lease=claim(q,identifier)
    snapshot=ExtractionSnapshot.model_validate(lease.payload)
    recorder=Recorder(q.sessions,lease)
    call_id=recorder.start(snapshot,1,agent_name='evidence_extraction',purpose='extraction')
    with q.sessions() as db:
        job=store.get(db,identifier);job.lease_expires_at=store.clock(db)-timedelta(seconds=1);db.commit()
        jobs.recover(db);db.commit()
    recorder.response(call_id,{'usage':{'prompt_tokens':10,'completion_tokens':2,'total_tokens':12}})
    with q.sessions() as db:
        record=db.get(LLMCall,call_id)
        assert record.status=='interrupted' and record.total_tokens==12
        assert db.scalar(select(func.count()).select_from(EvidenceExtraction))==0
    with pytest.raises(LeaseLost):recorder.start(snapshot,2,call_id,agent_name='evidence_extraction',purpose='extraction')


def test_historical_queued_labels_extract_and_persist_current_contract(queue,monkeypatch):
    q=queue;case=prepare(q,monkeypatch)
    insert=store.insert_once
    def old_job(db,values):
        values={**values,"payload":{**values["payload"],"prompt_version":"evidence-v1","schema_version":"historical-schema"}}
        return insert(db,values)
    monkeypatch.setattr(store,"insert_once",old_job)
    identifier=submit(q,case)
    mock(monkeypatch,[output()])
    worker=Worker(sessions=q.sessions);worker.register();assert worker.tick()
    with q.sessions() as db:
        job=store.get(db,identifier)
        assert job.status=="succeeded",job.failure_code
        assert job.payload["prompt_version"]=="evidence-v1" and job.payload["schema_version"]=="historical-schema"
        result=store.result(db,identifier).data
        assert "prompt_version" not in result and "schema_version" not in result
        run=db.scalar(select(EvidenceExtraction).where(EvidenceExtraction.job_id==identifier))
        assert run.parser_version=="source-parser-v1"
        call=db.scalar(select(LLMCall).where(LLMCall.job_id==identifier))
        assert call.agent_name=="evidence_extraction"
        view=evidence.status(db,SimpleNamespace(user=store.user(db,q.user_id)),case.app,case.document,identifier)
        assert view["status"]=="succeeded"
