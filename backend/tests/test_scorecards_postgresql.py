"""Real PG worker execution/concurrency with mocked Alibaba responses; never live calls."""
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
import json
from datetime import timedelta
from sqlalchemy import func, select
from pydantic import SecretStr

from test_jobs_postgresql import queue  # noqa: F401
from test_admin_concurrency import isolated_admin_engine  # noqa: F401
from test_scorecards import output
from test_vacancies import brief
from app.agents import scorecard_drafting as agent
from app.crud import jobs as store
from app.models import JobResult, ScorecardApplication
from app.schemas.scorecard import GenerationRequest, ApplyRequest, GenerationSnapshot
from app.schemas.vacancy import RoleBriefInput
from app.services import jobs, vacancies, scorecards
from app.workers.process_jobs import Worker


def prepare(q, monkeypatch):
    q.settings.dashscope_api_key=SecretStr("synthetic-worker-key")
    q.settings.demo_jobs_enabled=False
    for module in [agent,scorecards]: monkeypatch.setattr(module,"get_settings",lambda:q.settings)
    with q.sessions() as db:
        vacancy=vacancies.create(db,RoleBriefInput(**brief()),q.user_id)
        return vacancy["id"],vacancy["versions"][0]["id"]


def submit(q,vacancy_id,config_id,key="worker-scorecard-001"):
    with q.sessions() as db:
        return scorecards.enqueue(db,SimpleNamespace(user=store.user(db,q.user_id)),vacancy_id,config_id,GenerationRequest(revision=1),key)["id"]


def test_worker_runs_real_task_with_demo_disabled_and_retries_provider(queue,monkeypatch):
    q=queue; vid,cid=prepare(q,monkeypatch); identifier=submit(q,vid,cid)
    calls=[]
    def generate(self,snapshot,messages,context):
        calls.append(snapshot)
        if len(calls)==1: raise agent.ProviderError("provider_temporary",retry=True)
        return json.dumps(output())
    monkeypatch.setattr(agent.AlibabaProvider,"generate",generate)
    worker=Worker(sessions=q.sessions);worker.register()
    assert worker.tick()
    with q.sessions() as db:
        job=store.get(db,identifier)
        assert job.status=="queued" and job.failure_code=="provider_temporary" and job.attempts==1
        job.available_at=store.clock(db)-timedelta(seconds=1);db.commit()
    assert worker.tick()
    with q.sessions() as db:
        job=store.get(db,identifier)
        assert job.status=="succeeded" and job.attempts==2
        assert store.result(db,identifier).data["provider"]=="alibaba"
        assert db.scalar(select(func.count()).select_from(JobResult))==1
    assert len(calls)==2


def test_invalid_output_repairs_are_bounded_not_retried_as_jobs(queue,monkeypatch):
    q=queue; vid,cid=prepare(q,monkeypatch);identifier=submit(q,vid,cid)
    calls=[]
    def invalid(*args): calls.append(1);return "not JSON"
    monkeypatch.setattr(agent.AlibabaProvider,"generate",invalid)
    worker=Worker(sessions=q.sessions);worker.register();assert worker.tick()
    assert len(calls)==q.settings.scorecard_repair_attempts+1
    with q.sessions() as db:
        job=store.get(db,identifier)
        assert job.status=="failed" and job.attempts==1 and job.failure_code=="invalid_model_output"
        assert store.result(db,identifier) is None


def test_parallel_idempotent_generation_and_single_application(queue,monkeypatch):
    q=queue;vid,cid=prepare(q,monkeypatch)
    with ThreadPoolExecutor(max_workers=4) as pool:
        identifiers=list(pool.map(lambda _:submit(q,vid,cid),range(4)))
    assert len(set(identifiers))==1
    monkeypatch.setattr(agent.AlibabaProvider,"generate",lambda *args:json.dumps(output()))
    worker=Worker(sessions=q.sessions);worker.register();assert worker.tick()
    def apply(_):
        with q.sessions() as db:
            auth=SimpleNamespace(user=store.user(db,q.user_id))
            try:
                return scorecards.apply(db,auth,vid,cid,identifiers[0],ApplyRequest(revision=1,review_confirmed=True))["id"]
            except vacancies.VacancyError as error:
                assert error.status==409;return None
    with ThreadPoolExecutor(max_workers=4) as pool: applied=list(pool.map(apply,range(4)))
    assert len([x for x in applied if x])==1
    with q.sessions() as db:
        assert db.scalar(select(func.count()).select_from(ScorecardApplication))==1
        assert db.scalar(select(func.count()).select_from(JobResult))==1


def test_concurrent_completion_refreshes_cached_job_after_lock(queue,monkeypatch):
    from threading import Barrier
    from app.models import AuditEvent
    q=queue;vid,cid=prepare(q,monkeypatch);identifier=submit(q,vid,cid)
    with q.sessions() as db:
        worker=store.register_worker(db,"completion-race");db.commit()
        lease=jobs.claim(db,worker.id);db.commit()
    monkeypatch.setattr(agent.AlibabaProvider,"generate",lambda *args:json.dumps(output()))
    result=agent.draft(SimpleNamespace(check=lambda:None),GenerationSnapshot.model_validate(lease.payload))
    barrier=Barrier(2)
    def complete(_):
        with q.sessions() as db:
            cached=store.get(db,identifier)
            assert cached.status=="running"
            barrier.wait(timeout=5)
            success=jobs.complete(db,lease,result);db.commit()
            return success
    with ThreadPoolExecutor(max_workers=2) as pool: completed=list(pool.map(complete,range(2)))
    assert sorted(completed)==[False,True]
    with q.sessions() as db:
        assert db.scalar(select(func.count()).select_from(JobResult))==1
        assert db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.action=="scorecard.proposal_saved"))==1
        assert db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.action=="job.succeeded"))==1


def test_historical_queued_labels_use_current_contract_and_complete(queue,monkeypatch):
    q=queue;vid,cid=prepare(q,monkeypatch)
    insert=store.insert_once
    def old_job(db,values):
        values={**values,"payload":{**values["payload"],"prompt_version":"scorecard-v1","schema_version":"historical-schema"}}
        return insert(db,values)
    monkeypatch.setattr(store,"insert_once",old_job)
    identifier=submit(q,vid,cid)
    seen=[]
    def generate(self,snapshot,messages,context):
        seen.append(snapshot)
        assert "Instructions:" in messages[0]["content"]
        return json.dumps(output())
    monkeypatch.setattr(agent.AlibabaProvider,"generate",generate)
    worker=Worker(sessions=q.sessions);worker.register();assert worker.tick()
    with q.sessions() as db:
        job=store.get(db,identifier)
        assert job.status=="succeeded",job.failure_code
        assert job.payload["prompt_version"]=="scorecard-v1" and job.payload["schema_version"]=="historical-schema"
        result=store.result(db,identifier).data
        assert result["prompt_version"]=="scorecard-v2" and result["schema_version"]=="scorecard-v1"
        view=scorecards.view(db,SimpleNamespace(user=store.user(db,q.user_id)),job)
        assert view["status"]=="succeeded"
    assert seen[0].prompt_version=="scorecard-v2"
