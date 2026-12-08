"""Isolated PostgreSQL worker transactions, call accounting and concurrent publication."""
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
import pytest
from pydantic import SecretStr
from sqlalchemy import select,func
from test_jobs_postgresql import queue
from test_admin_concurrency import isolated_admin_engine
from test_vacancies import brief,seed_scorecard
from app.agents.model_client import AlibabaProvider,ProviderError
from app.crud import jobs as store
from app.models import Questionnaire,QuestionnaireItem,JobResult,LLMCall,AuditEvent,VacancyConfiguration
from app.schemas.vacancy import RoleBriefInput
from app.schemas.questionnaire import GenerationRequest,PublishRequest,QuestionnaireSnapshot
from app.services import jobs,questionnaires as service,vacancies
from app.workers.process_jobs import Worker


def prepare(q,monkeypatch,payload=None):
    q.settings.dashscope_api_key=SecretStr("synthetic-key")
    monkeypatch.setattr(service,"get_settings",lambda:q.settings)
    with q.sessions() as db:
        auth=SimpleNamespace(user=store.user(db,q.user_id),roles=frozenset({"hr"}))
        v=vacancies.create(db,RoleBriefInput(**brief()),q.user_id)
        cfg=v["versions"][0]
        v=seed_scorecard(db,v["id"],cfg["id"],q.user_id,payload)
        cfg=v["versions"][0]
        vacancies.approve(db,vacancies.scoped(db,v["id"],q.user_id),vacancies.get_version(db,vacancies.scoped(db,v["id"],q.user_id),cfg["id"]),cfg["revision"],q.user_id)
        return v["id"],cfg["id"]


def enqueue(q,vid,cid,key="question-worker-001",request=None):
    with q.sessions() as db:
        return service.enqueue(db,SimpleNamespace(user=store.user(db,q.user_id),roles=frozenset({"hr"})),vid,cid,request or GenerationRequest(),key)["id"]


def provider(monkeypatch,*,invalid_first=False):
    calls=[]
    def generate(self,snapshot,messages,context):
        context.check();calls.append(messages)
        context.record_response({"id":"synthetic-request-"+str(len(calls)),"model":snapshot.model,
            "usage":{"prompt_tokens":11,"completion_tokens":9,"total_tokens":20}})
        if invalid_first and len(calls)==1:return '{"questions":[],"review_flags":[]}'
        return json.dumps({"questions":[{"rule_id":r.rule_id,"question":"Do you meet the stated certification requirement?"} for r in snapshot.rules],"review_flags":[]})
    monkeypatch.setattr(AlibabaProvider,"generate",generate)
    return calls


def test_real_worker_single_call_accounting_and_concurrent_publication(queue,monkeypatch):
    q=queue;vid,cid=prepare(q,monkeypatch);calls=provider(monkeypatch,invalid_first=False)
    identifier=enqueue(q,vid,cid)
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert set(pool.map(lambda _:enqueue(q,vid,cid),range(4)))=={identifier}
    worker=Worker(sessions=q.sessions);worker.register();assert worker.tick()
    with q.sessions() as db:
        assert store.get(db,identifier).status=="succeeded"
        record=db.scalar(select(Questionnaire).where(Questionnaire.job_id==identifier));qid=record.id
        assert db.scalar(select(func.count()).select_from(JobResult))==1
        logs=list(db.scalars(select(LLMCall).where(LLMCall.job_id==identifier).order_by(LLMCall.id)))
        assert [c.call_purpose for c in logs]==["generation"]
        assert len(logs)==1 and logs[0].parent_call_id is None
        assert all(c.agent_name=="clarification" and c.total_tokens==20 for c in logs)
        assert [c.validation_status for c in logs]==["passed"]
    revised=enqueue(q,vid,cid,"question-worker-revision",GenerationRequest(parent_questionnaire_id=qid,instruction="Make it shorter"))
    assert worker.tick()
    with q.sessions() as db:other=db.scalar(select(Questionnaire.id).where(Questionnaire.job_id==revised))
    def publish(qid):
        with q.sessions() as db:
            auth=SimpleNamespace(user=store.user(db,q.user_id),roles=frozenset({"hr"}))
            try:service.publish(db,auth,vid,cid,qid,PublishRequest(review_confirmed=True));return 200
            except jobs.JobError as e:return e.status
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(publish,[qid,other]))==[200,409]
    with q.sessions() as db:
        assert db.scalar(select(func.count()).select_from(Questionnaire).where(Questionnaire.status=="published"))==1
        assert db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.action=="questionnaire.published"))==1


def test_expired_lease_cannot_save_and_completion_is_atomic(queue,monkeypatch):
    q=queue;vid,cid=prepare(q,monkeypatch);provider(monkeypatch)
    identifier=enqueue(q,vid,cid)
    with q.sessions() as db:
        worker=store.register_worker(db,"question-test");db.commit();lease=jobs.claim(db,worker.id);db.commit()
    snapshot=QuestionnaireSnapshot.model_validate(lease.payload)
    result={"configuration_id":cid,"source_revision":snapshot.source_revision,"draft":{"questions":[],"review_flags":[{"rule_id":r.rule_id,"reason":"Needs review"} for r in snapshot.rules]},"provider":snapshot.provider,"model":snapshot.model,"model_calls":1}
    with q.sessions() as db:
        assert jobs.complete(db,lease,result);db.rollback()
    with q.sessions() as db:
        assert db.scalar(select(func.count()).select_from(Questionnaire))==0
        assert db.scalar(select(func.count()).select_from(JobResult))==0
        assert jobs.complete(db,lease,result);db.commit()
    with q.sessions() as db:
        assert not jobs.complete(db,lease,result);db.commit()
        assert db.scalar(select(func.count()).select_from(Questionnaire))==1
    other=enqueue(q,vid,cid,"question-stale-lease")
    with q.sessions() as db:
        newer=jobs.claim(db,worker.id);db.commit()
        store.get(db,other).lease_expires_at=store.clock(db)-timedelta(seconds=1);db.commit()
        assert not jobs.complete(db,newer,result);db.commit()
        assert db.scalar(select(func.count()).select_from(Questionnaire))==1


def test_questionnaire_retry_and_stale_source(queue,monkeypatch):
    q=queue;vid,cid=prepare(q,monkeypatch)
    calls=provider(monkeypatch)
    original=AlibabaProvider.generate
    attempts=[]
    def temporary(self,snapshot,messages,context):
        attempts.append(1)
        if len(attempts)==1:raise ProviderError("provider_temporary",retry=True)
        return original(self,snapshot,messages,context)
    monkeypatch.setattr(AlibabaProvider,"generate",temporary)
    identifier=enqueue(q,vid,cid)
    worker=Worker(sessions=q.sessions);worker.register();assert worker.tick()
    with q.sessions() as db:
        row=store.get(db,identifier);assert row.status=="queued" and row.attempts==1
        row.available_at=store.clock(db)-timedelta(seconds=1);db.commit()
    assert worker.tick()
    with q.sessions() as db:
        assert store.get(db,identifier).status=="succeeded"
        assert db.scalar(select(func.count()).select_from(Questionnaire))==1
        assert db.scalar(select(func.count()).select_from(JobResult))==1
    # Archiving the vacancy revokes execution scope; no additional draft is saved.
    other=enqueue(q,vid,cid,"question-source-archived")
    with q.sessions() as db:
        lease=jobs.claim(db,worker.identifier);db.commit()
        vacancy=vacancies.scoped(db,vid,q.user_id,lock=True);vacancy.status="archived";db.commit()
    snap=QuestionnaireSnapshot.model_validate(lease.payload)
    result={"configuration_id":cid,"source_revision":snap.source_revision,"draft":{"questions":[],"review_flags":[{"rule_id":r.rule_id,"reason":"Requires HR"} for r in snap.rules]},"provider":snap.provider,"model":snap.model,"model_calls":1}
    with q.sessions() as db:
        assert not jobs.complete(db,lease,result);db.commit()
        assert store.get(db,other).failure_code=="scope_revoked"
        assert db.scalar(select(func.count()).select_from(Questionnaire))==1


def test_new_approved_configuration_marks_inflight_draft_stale(queue,monkeypatch):
    q=queue;vid,cid=prepare(q,monkeypatch)
    identifier=enqueue(q,vid,cid)
    with q.sessions() as db:
        worker=store.register_worker(db,"question-config-change");db.commit()
        lease=jobs.claim(db,worker.id);db.commit()
        vacancy=vacancies.scoped(db,vid,q.user_id,lock=True)
        changed=vacancies.clone(db,vacancy,q.user_id,cid)
        newest=changed["versions"][0]
        vacancy=vacancies.scoped(db,vid,q.user_id,lock=True)
        configuration=vacancies.get_version(db,vacancy,newest["id"])
        vacancies.approve(db,vacancy,configuration,configuration.revision,q.user_id)
    snap=QuestionnaireSnapshot.model_validate(lease.payload)
    result={"configuration_id":cid,"source_revision":snap.source_revision,"draft":{"questions":[],"review_flags":[{"rule_id":r.rule_id,"reason":"Review wording"} for r in snap.rules]},"provider":snap.provider,"model":snap.model,"model_calls":1}
    with q.sessions() as db:
        assert jobs.complete(db,lease,result);db.commit()
        row=db.scalar(select(Questionnaire).where(Questionnaire.job_id==identifier))
        assert row.stale_at_completion and row.status=="draft"
        auth=SimpleNamespace(user=store.user(db,q.user_id),roles=frozenset({"hr"}))
        with pytest.raises(jobs.JobError,match="stale"):service.publish(db,auth,vid,cid,row.id,PublishRequest(review_confirmed=True))


@pytest.mark.parametrize("policy",["all","any"])
def test_worker_saves_multiple_conditions_per_rule_atomically(queue,monkeypatch,policy):
    from test_vacancies import scorecard
    q=queue;payload=scorecard();payload["mandatory_rules"]=[{"name":"Arrangement","requirement":f"Hold certification A {'AND' if policy=='all' else 'OR'} certification B."}]
    vid,cid=prepare(q,monkeypatch,payload)
    def generate(self,snapshot,messages,context):
        context.check();context.record_response({"id":"synthetic-compound","model":snapshot.model,"usage":{"prompt_tokens":13,"completion_tokens":17,"total_tokens":30}})
        rule_id=snapshot.rules[0].rule_id
        return json.dumps({"questions":[{"rule_id":rule_id,"question":"Do you hold certification A?","combination":policy},
            {"rule_id":rule_id,"question":"Do you hold certification B?","combination":policy}],"review_flags":[]})
    monkeypatch.setattr(AlibabaProvider,"generate",generate)
    identifier=enqueue(q,vid,cid)
    worker=Worker(sessions=q.sessions);worker.register();assert worker.tick()
    with q.sessions() as db:
        assert store.get(db,identifier).status=="succeeded"
        record=db.scalar(select(Questionnaire).where(Questionnaire.job_id==identifier))
        items=list(db.scalars(select(QuestionnaireItem).where(QuestionnaireItem.questionnaire_id==record.id).order_by(QuestionnaireItem.position)))
        assert len(items)==2 and items[0].id!=items[1].id
        assert [item.position for item in items]==[1,2]
        assert {item.combination for item in items}=={policy}
        result=db.scalar(select(JobResult).where(JobResult.job_id==identifier)).data
        assert len(result["draft"]["questions"])==2
        assert db.scalar(select(LLMCall.total_tokens).where(LLMCall.job_id==identifier))==30
        assert not jobs.complete(db,SimpleNamespace(task_type="questionnaire.generate",job_id=identifier,worker_id=worker.identifier,attempt=1,token="expired"),result)
        assert db.scalar(select(func.count()).select_from(Questionnaire))==1
