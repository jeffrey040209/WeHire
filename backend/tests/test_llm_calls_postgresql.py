"""Independent accounting transactions on isolated PG schemas, with mocked providers."""
from contextlib import contextmanager
from datetime import timedelta
from types import SimpleNamespace
import json
import time
import httpx
import pytest
from sqlalchemy import func,select,text
from sqlalchemy.exc import IntegrityError

from test_jobs_postgresql import queue  # noqa: F401
from test_admin_concurrency import isolated_admin_engine  # noqa: F401
from test_scorecards_postgresql import prepare, submit
from test_llm_calls import response,usage
from app.agents import scorecard_drafting as agent
from app.crud import jobs as store, llm_calls as calls
from app.models import LLMCall, JobResult
from app.schemas.scorecard import GenerationSnapshot
from app.services import jobs
from app.services.llm_calls import Recorder,CallLoggingError,summary
from app.workers.handlers import LeaseLost
from app.workers.process_jobs import Worker


def claim(q,identifier):
    with q.sessions() as db:
        worker=store.register_worker(db,"accounting-test");db.commit()
        lease=jobs.claim(db,worker.id);db.commit()
        assert lease.job_id==identifier
        return lease


def mocked_worker(q,monkeypatch,responses):
    responses=iter(responses)
    cls=agent.AlibabaProvider
    def respond(request):
        status,data=next(responses)
        return httpx.Response(status,json=data)
    monkeypatch.setattr(agent,"AlibabaProvider",lambda:cls(q.settings,transport=httpx.MockTransport(respond)))
    worker=Worker(sessions=q.sessions);worker.register()
    return worker


def test_repair_records_and_totals_survive_job_rollback(queue,monkeypatch):
    q=queue;vid,cid=prepare(q,monkeypatch);identifier=submit(q,vid,cid);lease=claim(q,identifier)
    responses=iter([response(content="{}",usage=usage()),response(usage={"prompt_tokens":200,"completion_tokens":50,"total_tokens":250})])
    depth=[0]
    @contextmanager
    def sessions():
        with q.sessions() as db:
            depth[0]+=1
            try:yield db
            finally:depth[0]-=1
    def respond(request):
        assert depth[0]==0,"Provider called while accounting transaction open"
        return httpx.Response(200,json=next(responses))
    provider=agent.AlibabaProvider(q.settings,transport=httpx.MockTransport(respond))
    ctx=SimpleNamespace(check=lambda:None,deadline=time.monotonic()+20,llm_recorder=Recorder(sessions,lease))
    result=agent.draft(ctx,GenerationSnapshot.model_validate(lease.payload),provider=provider)
    with pytest.raises(RuntimeError),q.sessions() as db:
        assert jobs.complete(db,lease,result)
        raise RuntimeError("crash before result commit")
    with q.sessions() as db:
        assert store.result(db,identifier) is None
        data=summary(db,identifier)
    rows=data["llm_calls"]
    assert len(rows)==2 and rows[1]["parent_call_id"]==rows[0]["id"]
    assert [r["call_purpose"] for r in rows]==["generation","repair"]
    assert [r["validation_status"] for r in rows]==["failed","passed"]
    assert all(r["status"]=="completed" for r in rows)
    assert data["llm_usage"]["reported_totals"]["total_tokens"]==375
    assert set(data["llm_usage"]["reported_totals"])=={"input_tokens","output_tokens","total_tokens"}
    assert set(data["llm_usage"]["unknown_by_field"])=={"input_tokens","output_tokens","total_tokens"}
    assert data["llm_usage"]["coverage"]=="reported"
    assert all(r["duration_ms"]>=0 and r["completed_at"] for r in rows)


def test_retries_missing_usage_and_job_api_scope(queue,monkeypatch):
    q=queue;vid,cid=prepare(q,monkeypatch);identifier=submit(q,vid,cid)
    worker=mocked_worker(q,monkeypatch,[(503,{"request_id":"failed-request"}),(200,response(usage=usage()))])
    assert worker.tick()
    with q.sessions() as db:
        job=store.get(db,identifier);assert job.status=="queued"
        job.available_at=store.clock(db)-timedelta(seconds=1);db.commit()
    assert worker.tick()
    with q.sessions() as db:
        auth=SimpleNamespace(user=store.user(db,q.user_id))
        data=jobs.status(db,auth,identifier)
        assert [r["attempt"] for r in data["llm_calls"]]==[1,2]
        assert [r["status"] for r in data["llm_calls"]]==["failed","completed"]
        assert data["llm_usage"]["reported_totals"]["total_tokens"]==125
        assert data["llm_usage"]["unknown_usage_calls"]==1
        assert data["llm_usage"]["coverage"]=="partial"
        assert all(r["parent_call_id"] is None for r in data["llm_calls"])


def test_lost_lease_keeps_received_usage_but_cannot_save_result(queue,monkeypatch):
    q=queue;vid,cid=prepare(q,monkeypatch);identifier=submit(q,vid,cid);lease=claim(q,identifier)
    recorder=Recorder(q.sessions,lease);lost=[False]
    def check():
        if lost[0]:raise LeaseLost()
    def respond(request):
        with q.sessions() as db:
            store.get(db,identifier).lease_expires_at=store.clock(db)-timedelta(seconds=1);db.commit()
        lost[0]=True
        return httpx.Response(200,json=response(usage=usage()))
    provider=agent.AlibabaProvider(q.settings,transport=httpx.MockTransport(respond))
    ctx=SimpleNamespace(check=check,deadline=time.monotonic()+20,llm_recorder=recorder)
    with pytest.raises(LeaseLost):agent.draft(ctx,GenerationSnapshot.model_validate(lease.payload),provider=provider)
    with q.sessions() as db:
        data=summary(db,identifier)
        assert data["llm_calls"][0]["status"]=="interrupted"
        assert data["llm_usage"]["reported_totals"]["total_tokens"]==125
        assert store.result(db,identifier) is None
        assert not jobs.complete(db,lease,{})


def test_abandoned_request_recovery_late_usage_and_duplicates(queue,monkeypatch):
    q=queue;vid,cid=prepare(q,monkeypatch);identifier=submit(q,vid,cid);lease=claim(q,identifier)
    snapshot=GenerationSnapshot.model_validate(lease.payload);recorder=Recorder(q.sessions,lease)
    call_id=recorder.start(snapshot,1)
    with pytest.raises(CallLoggingError,match="llm_call_conflict"):recorder.start(snapshot,1)
    with q.sessions() as db:
        store.get(db,identifier).lease_expires_at=store.clock(db)-timedelta(seconds=1);db.commit()
        assert jobs.recover(db)==1;db.commit()
    with q.sessions() as db:
        row=calls.get(db,call_id)
        assert row.status=="interrupted" and row.total_tokens is None
        assert summary(db,identifier)["llm_usage"]["unknown_usage_calls"]==1
    # A late response can fill in usage independently of the now-expired job lease.
    recorder.response(call_id,response(usage=usage()))
    recorder.response(call_id,response(usage={"total_tokens":99999}))
    recorder.finish(call_id,"completed","passed",None,25)
    recorder.finish(call_id,"failed","not_run","provider_request",100)
    with q.sessions() as db:
        row=calls.get(db,call_id)
        assert row.total_tokens==125 and row.status=="completed" and row.duration_ms==25
        assert len(calls.for_job(db,identifier))==1
        with pytest.raises(ValueError),db.begin_nested():row.total_tokens=999;db.flush()
        with pytest.raises(ValueError),db.begin_nested():row.deleted_at=store.clock(db);db.flush()


def test_provider_timeout_has_unknown_tokens_and_safe_failure(queue,monkeypatch):
    q=queue;vid,cid=prepare(q,monkeypatch);identifier=submit(q,vid,cid)
    cls=agent.AlibabaProvider
    def timeout(request):raise httpx.ReadTimeout("private-provider-detail",request=request)
    monkeypatch.setattr(agent,"AlibabaProvider",lambda:cls(q.settings,transport=httpx.MockTransport(timeout)))
    worker=Worker(sessions=q.sessions);worker.register();assert worker.tick()
    with q.sessions() as db:
        data=summary(db,identifier)
        assert data["llm_calls"][0]["error_code"]=="provider_temporary"
        assert data["llm_usage"]["reported_totals"]["total_tokens"] is None
        assert "private-provider-detail" not in json.dumps(data)


def test_inconsistent_provider_totals_preserved_not_recalculated(queue,monkeypatch):
    q=queue;vid,cid=prepare(q,monkeypatch);identifier=submit(q,vid,cid)
    bad={"prompt_tokens":10,"completion_tokens":5,"total_tokens":99}
    worker=mocked_worker(q,monkeypatch,[(200,response(usage=bad))]);assert worker.tick()
    with q.sessions() as db:
        data=summary(db,identifier)
        assert data["llm_usage"]["reported_totals"]["total_tokens"]==99
        assert data["llm_usage"]["inconsistent_usage_calls"]==1


def test_logging_failure_prevents_unaccounted_provider_request(queue,monkeypatch):
    from sqlalchemy.exc import SQLAlchemyError
    q=queue;vid,cid=prepare(q,monkeypatch);identifier=submit(q,vid,cid)
    outbound=[]
    def fail_insert(*args):raise SQLAlchemyError("must-not-escape")
    monkeypatch.setattr(calls,"insert_once",fail_insert)
    monkeypatch.setattr(agent.AlibabaProvider,"generate",lambda *args:outbound.append(True))
    worker=Worker(sessions=q.sessions);worker.register();assert worker.tick()
    assert outbound==[]
    with q.sessions() as db:
        job=store.get(db,identifier)
        assert job.status=="failed" and job.attempts==1 and job.failure_code=="llm_logging_failed"
        assert calls.for_job(db,identifier)==[]


def test_concurrent_reservations_create_one_local_call(queue,monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    q=queue;vid,cid=prepare(q,monkeypatch);identifier=submit(q,vid,cid);lease=claim(q,identifier)
    snapshot=GenerationSnapshot.model_validate(lease.payload)
    def reserve(_):
        try:return Recorder(q.sessions,lease).start(snapshot,1)
        except CallLoggingError as error:
            assert error.code=="llm_call_conflict";return None
    with ThreadPoolExecutor(max_workers=4) as pool: identifiers=list(pool.map(reserve,range(4)))
    assert len([value for value in identifiers if value is not None])==1
    with q.sessions() as db:assert len(calls.for_job(db,identifier))==1


def test_partial_usage_keeps_missing_total_null_and_preserves_zero(queue,monkeypatch):
    q=queue;vid,cid=prepare(q,monkeypatch);identifier=submit(q,vid,cid)
    worker=mocked_worker(q,monkeypatch,[(200,response(usage={"prompt_tokens":0,"completion_tokens":0}))]);assert worker.tick()
    with q.sessions() as db:
        data=summary(db,identifier)
        assert data["llm_usage"]["reported_totals"]["input_tokens"]==0
        assert data["llm_usage"]["reported_totals"]["output_tokens"]==0
        assert data["llm_usage"]["reported_totals"]["total_tokens"] is None
        assert data["llm_usage"]["unknown_usage_calls"]==1
        assert data["llm_calls"][0]["usage_consistent"] is None


def test_validation_diagnostics_are_independent_immutable_and_in_summary(queue, monkeypatch):
    q = queue
    vid, cid = prepare(q, monkeypatch)
    identifier = submit(q, vid, cid)
    lease = claim(q, identifier)
    recorder = Recorder(q.sessions, lease)
    snap = GenerationSnapshot.model_validate(lease.payload)
    call_id = recorder.start(snap, 1, None)
    recorder.response(call_id, response(usage=usage()))
    recorder.finish(call_id, 'completed', 'failed', 'invalid_model_output', 10,
        validation_errors=[{'type': 'missing', 'path': ['title'], 'input': 'SECRET'}])
    # A duplicate terminal callback cannot replace the first diagnostic or usage.
    recorder.finish(call_id, 'completed', 'failed', 'invalid_model_output', 99,
        validation_errors=[{'type': 'invalid_citation'}])
    with q.sessions() as db:
        row = summary(db, identifier)['llm_calls'][0]
        assert row['validation_errors'] == [{'type': 'missing', 'path': ['title']}]
        assert row['total_tokens'] == 125 and row['duration_ms'] == 10
        assert store.result(db, identifier) is None
