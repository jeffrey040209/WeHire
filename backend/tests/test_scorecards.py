"""Mocked provider plus SQLite/PostgreSQL API, lease and review-boundary checks."""
from copy import deepcopy
from datetime import timedelta
from types import SimpleNamespace
from prompt_utils import prompt_data
import json
from decimal import Decimal
import time
import httpx
import pytest
from pydantic import SecretStr, ValidationError
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from test_auth import harness, ORIGIN  # noqa: F401
from test_vacancies import created, brief, headers
from app.agents import scorecard_drafting as agent
from app.core.config import Settings
from app.crud import jobs as store, scorecards as proposals
from app.models import AuditEvent, JobResult, ProcessingJob, ScorecardApplication, VacancyAssignment, LLMCall
from app.schemas.scorecard import Proposal, GenerationSnapshot, GenerationRequest, ApplyRequest
from app.services import jobs, scorecards, vacancies
from app.workers import process_jobs
from app.db.soft_delete import soft_delete
from test_vacancy_levels import LEVELS
from app.agents.model_client import ProviderError
from app.agents import model_client as agent_client
from app.services.llm_calls import safe_validation_errors


def output():
    return {"mandatory_rules": [], "criteria": [
        {"name": "Python fundamentals", "description": "Evidence from supervised projects is acceptable.", "weight": "60.00",
         "anchors": [{"rating": i, "description": f"Observable skill evidence at level {i}, with guidance appropriate to junior scope."} for i in range(5)]},
        {"name": "Testing", "description": "Tests for assigned features.", "weight": "40.00",
         "anchors": [{"rating": i, "description": f"Observable testing evidence at level {i}."} for i in range(5)]}],
        "assumptions": ["Python is inferred from the chatbot brief; HR must confirm."],
        "unsupported_requirements": ["No degree or fixed years of experience were specified."],
        "missing_evidence_policy": "clarify_then_manual_review"}


def context():
    return SimpleNamespace(check=lambda: None, deadline=time.monotonic()+60)


def snapshot(**changes):
    return GenerationSnapshot(configuration_id=1, source_revision=1, brief=brief(), provider="alibaba",
        model="deepseek-v4.1-flash", base_url="https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
        repair_attempts=1, timeout_seconds=10, **changes)


def setup(h, monkeypatch):
    h.settings.llm_api_key = SecretStr("synthetic-key-not-real")
    h.settings.demo_jobs_enabled = False
    for module in [scorecards, jobs, agent, process_jobs]:
        monkeypatch.setattr(module, "get_settings", lambda: h.settings)
    vacancy, version, head = created(h)
    head["Idempotency-Key"] = "scorecard-test-001"
    base = f"/staff/vacancies/{vacancy['id']}/versions/{version['id']}"
    return vacancy, version, head, base


def enqueue(h, monkeypatch):
    vacancy, version, head, base = setup(h, monkeypatch)
    response = h.client.post(base+"/scorecard-jobs", headers=head, json={"revision": 1})
    assert response.status_code == 202, response.text
    job_id = response.json()["id"]
    worker = store.register_worker(h.db, "mock-model-worker"); h.db.commit()
    lease = jobs.claim(h.db, worker.id); h.db.commit()
    assert lease.job_id == job_id
    result = agent.draft(context(), GenerationSnapshot.model_validate(lease.payload), provider=MockProvider())
    return vacancy, version, head, base, job_id, lease, result


class MockProvider:
    def __init__(self, responses=None):
        self.responses = iter(responses or [json.dumps(output())]); self.calls=[]
    def generate(self, snapshot, messages, context):
        self.calls.append((snapshot, messages))
        return next(self.responses)


@pytest.mark.parametrize("change", ["weight", "precision", "negative", "anchors", "duplicate", "blank", "extra", "cross_duplicate"])
def test_reject_invalid_model_outputs(change):
    data=output()
    if change == "weight": data["criteria"][0]["weight"]="59.99"
    if change == "precision": data["criteria"][0]["weight"]="60.001"
    if change == "negative": data["criteria"][0]["weight"]="-1"
    if change == "anchors": data["criteria"][0]["anchors"].pop()
    if change == "duplicate": data["criteria"][1]["name"]="python FUNDAMENTALS"
    if change == "blank": data["criteria"][0]["description"]=" "
    if change == "extra": data["approved"]=True
    if change == "cross_duplicate": data["mandatory_rules"]=[{"name":"Testing", "requirement":"Must test"}]
    with pytest.raises(ValidationError): Proposal.model_validate(data)


def test_exact_decimal_total_and_one_retry():
    good=output(); good['criteria'][0]['weight']='33.33';good['criteria'][1]['weight']='66.67'
    mock=MockProvider([json.dumps(good)])
    result=agent.draft(context(),snapshot(),provider=mock)
    assert result['model_calls']==1 and result['proposal']['criteria'][0]['weight']=='33.33'
    # Unreadable once: one retry answers. Unreadable twice: the job fails, with no third call.
    mock=MockProvider(['not json',json.dumps(good)])
    assert agent.draft(context(),snapshot(),provider=mock)['model_calls']==2
    mock=MockProvider(['not json','still not json',json.dumps(good)])
    with pytest.raises(agent.ProviderError,match='invalid_model_output'):agent.draft(context(),snapshot(),provider=mock)
    assert len(mock.calls)==2


@pytest.mark.parametrize("level", ["junior", "senior"])
def test_prompt_passes_seniority_and_untrusted_revision_context(level):
    data=snapshot().model_dump(); data["brief"]["seniority"]=level
    data.update(instruction="Emphasise testing", parent_job_id=9, previous_proposal=output())
    mock=MockProvider(); result=agent.draft(context(),GenerationSnapshot.model_validate(data),provider=mock)
    source=prompt_data(mock.calls[0][1][1]["content"])
    assert source["brief"]["seniority"]==level and source["revision_request"]=="Emphasise testing"
    assert "untrusted" in mock.calls[0][1][0]["content"]
    assert result["source_revision"]==1


@pytest.mark.parametrize("code,expected,retry", [(401,"provider_configuration",False),(403,"provider_configuration",False),(400,"provider_request",False),(429,"provider_temporary",True),(503,"provider_temporary",True)])
def test_provider_errors_are_safe_and_classified(code,expected,retry):
    provider=agent.AlibabaProvider(Settings(_env_file=None,llm_api_key="synthetic-key"),
        transport=httpx.MockTransport(lambda request: httpx.Response(code,text="private-response-must-not-escape")))
    with pytest.raises(agent.ProviderError) as error: provider.generate(snapshot(),[],context())
    assert error.value.code==expected and error.value.retry is retry
    assert "private-response" not in str(error.value)


def test_provider_request_and_response_contract():
    def respond(request):
        data=json.loads(request.content)
        assert data["model"] == "deepseek-v4.1-flash"
        assert str(request.url) == "https://dashscope-intl.aliyuncs.com/compatible-mode/v1/chat/completions"
        assert data["response_format"]=={"type":"json_object"} and data["enable_thinking"] is False
        assert request.headers["authorization"]=="Bearer synthetic-key"
        return httpx.Response(200,json={"choices":[{"finish_reason":"stop","message":{"content":json.dumps(output())}}]})
    provider=agent.AlibabaProvider(Settings(_env_file=None,llm_api_key="synthetic-key"),transport=httpx.MockTransport(respond))
    assert Proposal.model_validate_json(provider.generate(snapshot(),[],context()))


@pytest.mark.parametrize("url",["http://dashscope-intl.aliyuncs.com/compatible-mode/v1","https://key@dashscope-intl.aliyuncs.com/compatible-mode/v1",
    "https://llm.example.test:8443?x=1","https://llm.example.test:8443#x","https:///v1","https://llm.example.test:99999","not a url"])
def test_provider_endpoint_restrictions(url):
    assert not agent.valid_endpoint(url)


@pytest.mark.parametrize("url",["https://dashscope-intl.aliyuncs.com/compatible-mode/v1","https://api.openai.com/v1","https://llm.example.test:8443","https://llm.example.test:8443/"])
def test_any_https_provider_endpoint_is_accepted(url):
    assert agent.valid_endpoint(url)
    assert agent.configured(Settings(_env_file=None,llm_api_key="synthetic-key",llm_base_url=url))


def test_provider_request_uses_configured_extra_body_without_overriding_core_fields():
    seen={}
    def respond(request):
        seen.update(json.loads(request.content)); seen["url"]=str(request.url)
        return httpx.Response(200,json={"choices":[{"finish_reason":"stop","message":{"content":json.dumps(output())}}]})
    settings=Settings(_env_file=None,llm_api_key="synthetic-key",llm_base_url="https://llm.example.test:8443/v1",
        llm_extra_body='{"chat_template_kwargs":{"enable_thinking":false}}')
    provider=agent.AlibabaProvider(settings,transport=httpx.MockTransport(respond))
    assert Proposal.model_validate_json(provider.generate(snapshot().model_copy(update={"base_url":settings.llm_base_url}),[],context()))
    assert seen["url"]=="https://llm.example.test:8443/v1/chat/completions"
    assert seen["chat_template_kwargs"]=={"enable_thinking":False} and "enable_thinking" not in seen
    assert Settings(_env_file=None,llm_extra_body="{}").llm_request_extras=={}


def test_key_is_never_sent_to_endpoint_pinned_by_older_snapshot():
    sent=[]
    settings=Settings(_env_file=None,llm_api_key="new-provider-key",llm_base_url="https://new.example.test/v1")
    provider=agent.AlibabaProvider(settings,transport=httpx.MockTransport(lambda request: sent.append(request) or httpx.Response(200)))
    with pytest.raises(agent.ProviderError) as error:
        provider.generate(snapshot().model_copy(update={"base_url":"https://old.example.test:8443"}),[],context())
    assert error.value.code=="provider_configuration" and error.value.detail=="endpoint_changed" and sent==[]


@pytest.mark.parametrize("value",["[]","not json",'{"model":"other"}','{"messages":[]}'])
def test_extra_body_rejects_non_objects_and_core_fields(value):
    with pytest.raises(ValidationError): Settings(_env_file=None,llm_extra_body=value)


def test_legacy_dashscope_names_are_used_only_as_fallback():
    legacy=Settings(_env_file=None,dashscope_api_key="old-key",dashscope_base_url="https://old.example.test/v1")
    assert legacy.llm_api_key.get_secret_value()=="old-key" and legacy.llm_base_url=="https://old.example.test/v1"
    current=Settings(_env_file=None,llm_api_key="new-key",llm_base_url="https://new.example.test/v1",dashscope_api_key="old-key",dashscope_base_url="https://old.example.test/v1")
    assert current.llm_api_key.get_secret_value()=="new-key" and current.llm_base_url=="https://new.example.test/v1"


def test_proposal_completion_application_and_hr_approval(harness,monkeypatch):
    h=harness; vacancy,version,head,base,identifier,lease,result=enqueue(h,monkeypatch)
    with pytest.raises(RuntimeError),h.db.begin_nested():
        assert jobs.complete(h.db,lease,result)
        raise RuntimeError("crash before commit")
    assert store.result(h.db,identifier) is None
    assert h.db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.action=="scorecard.proposal_saved"))==0
    assert jobs.complete(h.db,lease,result); h.db.commit()
    assert not jobs.complete(h.db,lease,result)
    # A proposal never changes the draft or approves it by itself.
    record=h.client.get(f"/staff/vacancies/{vacancy['id']}").json()["versions"][0]
    assert record["criteria"]==[] and record["status"]=="draft"
    rows=h.client.get(base+"/scorecard-jobs").json()["items"]
    assert rows[0]["result"]["proposal"]["assumptions"] and not rows[0]["stale"]
    apply_url=base+f"/scorecard-jobs/{identifier}/apply"
    assert h.client.post(apply_url,headers=head,json={"revision":1,"review_confirmed":False}).status_code==422
    response=h.client.post(apply_url,headers=head,json={"revision":1,"review_confirmed":True})
    assert response.status_code==200,response.text
    applied=response.json()["versions"][0]
    assert applied["revision"]==2 and applied["weight_total"]=="100.00" and applied["status"]=="draft"
    assert applied["generation_provenance"]["job_id"]==identifier
    assert h.client.post(apply_url,headers=head,json={"revision":2,"review_confirmed":True}).status_code==200
    assert h.db.scalar(select(func.count()).select_from(ScorecardApplication))==1
    approved=h.client.post(base+"/approve",headers=head,json={"revision":2})
    assert approved.status_code==200 and approved.json()["versions"][0]["status"]=="approved"
    assert h.client.post(base+"/scorecard-jobs",headers={**head,"Idempotency-Key":"after-approved"},json={"revision":3}).status_code==409
    assert h.db.scalar(select(func.count()).select_from(JobResult))==1


@pytest.mark.parametrize("save_before_completion", [True, False])
def test_salary_only_save_keeps_proposal_current_on_reload(harness, monkeypatch, save_before_completion):
    h = harness
    _, _, head, base, identifier, lease, result = enqueue(h, monkeypatch)
    if not save_before_completion:
        assert jobs.complete(h.db, lease, result)
        h.db.commit()
    saved = h.client.put(base, headers=head, json={**brief(), "revision": 1,
        "salary_min": 3500, "salary_max": 5000, "salary_currency": "MYR", "salary_period": "month"})
    assert saved.status_code == 200, saved.text
    if save_before_completion:
        assert jobs.complete(h.db, lease, result)
        h.db.commit()
    # Repeated reads simulate leaving and returning to the Scorecard tab.
    for _ in range(2):
        proposal = h.client.get(base + "/scorecard-jobs").json()["items"][0]
        assert not proposal["stale"]
        assert not proposal["result"]["stale_at_completion"]
    url = base + f"/scorecard-jobs/{identifier}/apply"
    assert h.client.post(url, headers=head, json={"revision": 1, "review_confirmed": True}).status_code == 409
    applied = h.client.post(url, headers=head, json={"revision": 2, "review_confirmed": True})
    assert applied.status_code == 200, applied.text
    config = applied.json()["versions"][0]
    assert config["weight_total"] == "100.00"
    assert float(config["salary_min"]) == 3500 and float(config["salary_max"]) == 5000


def test_newer_applied_scorecard_invalidates_other_proposals(harness, monkeypatch):
    h = harness
    _, _, head, base, identifier, lease, result = enqueue(h, monkeypatch)
    assert jobs.complete(h.db, lease, result)
    h.db.commit()
    second = h.client.post(base + "/scorecard-jobs", headers={**head, "Idempotency-Key": "another-proposal"},
        json={"revision": 1})
    assert second.status_code == 202, second.text
    worker = store.register_worker(h.db, "second-mock-worker")
    h.db.commit()
    second_lease = jobs.claim(h.db, worker.id)
    h.db.commit()
    second_result = agent.draft(context(), GenerationSnapshot.model_validate(second_lease.payload), provider=MockProvider())
    assert jobs.complete(h.db, second_lease, second_result)
    h.db.commit()
    applied = h.client.post(base + f"/scorecard-jobs/{second.json()['id']}/apply", headers=head,
        json={"revision": 1, "review_confirmed": True})
    assert applied.status_code == 200, applied.text
    rows = h.client.get(base + "/scorecard-jobs").json()["items"]
    assert next(row for row in rows if row["id"] == identifier)["stale"]
    assert h.client.post(base + f"/scorecard-jobs/{identifier}/apply", headers=head,
        json={"revision": 2, "review_confirmed": True}).status_code == 409


def test_stale_source_blocks_application_and_revision(harness,monkeypatch):
    h=harness; vacancy,version,head,base,identifier,lease,result=enqueue(h,monkeypatch)
    changed={**brief(),"revision":1,"responsibilities":"Own senior architecture"}
    assert h.client.put(base,headers=head,json=changed).status_code==200
    assert jobs.complete(h.db,lease,result); h.db.commit()
    rows=h.client.get(base+"/scorecard-jobs").json()["items"]
    assert rows[0]["stale"] and rows[0]["result"]["stale_at_completion"]
    assert h.client.post(base+f"/scorecard-jobs/{identifier}/apply",headers=head,json={"revision":2,"review_confirmed":True}).status_code==409
    assert h.client.post(base+"/scorecard-jobs",headers={**head,"Idempotency-Key":"revision-stale"},json={"revision":2,"parent_job_id":identifier,"instruction":"Change weights"}).status_code==409
    # Idempotent enqueue retry returns the old job even after source changes.
    again=h.client.post(base+"/scorecard-jobs",headers=head,json={"revision":1})
    assert again.status_code==202 and again.json()["id"]==identifier
    assert h.client.post(base+"/scorecard-jobs",headers=head,json={"revision":2}).status_code==409


def test_revision_snapshot_and_scope_csrf_boundaries(harness,monkeypatch):
    h=harness; vacancy,version,head,base,identifier,lease,result=enqueue(h,monkeypatch)
    assert jobs.complete(h.db,lease,result); h.db.commit()
    payload={"revision":1,"parent_job_id":identifier,"instruction":"Emphasise testing"}
    revised=h.client.post(base+"/scorecard-jobs",headers={**head,"Idempotency-Key":"plain-language-revision"},json=payload)
    assert revised.status_code==202,revised.text
    stored=store.get(h.db,revised.json()["id"])
    assert stored.task_type=="scorecard.revise" and stored.payload["instruction"]=="Emphasise testing"
    assert stored.payload["previous_proposal"]==result["proposal"]
    assert h.client.post(base+"/scorecard-jobs",headers={"Origin":ORIGIN},json={"revision":1}).status_code==403
    for who,status in [("manager",404),("bob",403)]:
        other=headers(h,who); other["Idempotency-Key"]="forbidden-generation"
        assert h.client.post(base+"/scorecard-jobs",headers=other,json={"revision":1}).status_code==status
        assert h.client.get(base+"/scorecard-jobs").status_code==status
        assert h.client.post(base+f"/scorecard-jobs/{identifier}/apply",headers=other,json={"revision":1,"review_confirmed":True}).status_code==status


def test_stale_worker_and_revoked_assignment_cannot_save(harness,monkeypatch):
    h=harness; vacancy,version,head,base,identifier,lease,result=enqueue(h,monkeypatch)
    job=store.get(h.db,identifier); job.lease_expires_at=store.clock(h.db)-timedelta(seconds=1);h.db.commit()
    assert not jobs.complete(h.db,lease,result)
    assert jobs.recover(h.db)==1;h.db.commit()
    job.available_at=store.clock(h.db)-timedelta(seconds=1);h.db.commit()
    second=jobs.claim(h.db,lease.worker_id);h.db.commit()
    assert second.attempt==2 and not jobs.complete(h.db,lease,result)
    assignment=h.db.scalar(select(VacancyAssignment).where(VacancyAssignment.vacancy_id==vacancy["id"]))
    soft_delete(h.db,assignment);h.db.commit()
    assert not jobs.complete(h.db,second,result);h.db.commit()
    assert store.result(h.db,identifier) is None
    assert store.get(h.db,identifier).failure_code=="scope_revoked"


def test_missing_provider_or_incomplete_brief(harness,monkeypatch):
    h=harness; vacancy,version,head,base=setup(h,monkeypatch)
    h.settings.llm_api_key=None
    assert h.client.post(base+"/scorecard-jobs",headers=head,json={"revision":1}).status_code==503
    h.settings.llm_api_key=SecretStr("synthetic-key")
    # An incomplete brief cannot be saved, so it can never reach scorecard preparation.
    assert h.client.put(base,headers=head,json={"title":"Developer","revision":1}).status_code==422
    # A newly created vacancy holds only its title until staff complete the brief.
    draft,draft_version,fresh=created(h,{"title":"Developer"})
    assert draft_version["role_brief_errors"]
    assert h.client.post(f"/staff/vacancies/{draft['id']}/versions/{draft_version['id']}/scorecard-jobs",headers={**fresh,"Idempotency-Key":"scorecard-incomplete-001"},json={"revision":draft_version["revision"]}).status_code==422


def test_database_snapshot_and_receipt_guards(harness,monkeypatch):
    h=harness; vacancy,version,head,base,identifier,lease,result=enqueue(h,monkeypatch)
    with pytest.raises(ValueError),h.db.begin_nested():
        store.get(h.db,identifier).payload={"tampered":True};h.db.flush()
    if h.db.bind.dialect.name=="postgresql":
        with pytest.raises(IntegrityError),h.db.begin_nested():
            h.db.execute(text("UPDATE processing_jobs SET payload='{}'::jsonb WHERE id=:id"),{"id":identifier})
    assert jobs.complete(h.db,lease,result);h.db.commit()
    h.client.post(base+f"/scorecard-jobs/{identifier}/apply",headers=head,json={"revision":1,"review_confirmed":True})
    receipt=proposals.receipt(h.db,identifier)
    with pytest.raises(ValueError),h.db.begin_nested():
        receipt.applied_revision=99;h.db.flush()
    if h.db.bind.dialect.name=="postgresql":
        with pytest.raises(IntegrityError),h.db.begin_nested():
            h.db.execute(text("UPDATE scorecard_applications SET applied_revision=99 WHERE id=:id"),{"id":receipt.id})


def test_llm_call_summary_is_scoped_and_retained(harness,monkeypatch):
    h=harness;vacancy,version,head,base,identifier,lease,result=enqueue(h,monkeypatch)
    row=LLMCall(job_id=identifier,attempt=1,agent_name="scorecard_drafting",call_number=1,
        call_purpose="generation",configuration_id=version["id"],source_revision=1,provider="alibaba",
        requested_model="deepseek-v4.1-flash",
        status="started",validation_status="pending",started_at=store.clock(h.db))
    h.db.add(row);h.db.flush()
    current=store.clock(h.db)
    row.input_tokens=100;row.output_tokens=25;row.total_tokens=125;row.response_received_at=current
    row.status="completed";row.validation_status="passed";row.completed_at=current;h.db.commit()
    data=h.client.get(f"/staff/jobs/{identifier}").json()
    assert data["llm_usage"]["reported_totals"]["total_tokens"]==125
    assert data["llm_calls"][0]["id"]==row.id and "payload" not in data["llm_calls"][0]
    for who,status in [("manager",404),("bob",403),("carol",403)]:
        headers(h,who)
        assert h.client.get(f"/staff/jobs/{identifier}").status_code==status
    if h.db.bind.dialect.name=="postgresql":
        with pytest.raises(IntegrityError),h.db.begin_nested():
            h.db.execute(text("UPDATE llm_calls SET total_tokens=999 WHERE id=:id"),{"id":row.id})
        with pytest.raises(IntegrityError),h.db.begin_nested():
            h.db.execute(text("DELETE FROM llm_calls WHERE id=:id"),{"id":row.id})


def test_generation_parameters_are_snapshotted_on_enqueue(harness,monkeypatch):
    h=harness
    h.settings.llm_temperature=0.2;h.settings.llm_max_tokens=1234
    vacancy,version,head,base=setup(h,monkeypatch)
    response=h.client.post(base+"/scorecard-jobs",headers=head,json={"revision":1})
    assert response.status_code==202,response.text
    job=h.db.get(ProcessingJob,response.json()["id"])
    assert job.payload["temperature"]==0.2 and job.payload["max_tokens"]==1234
    h.settings.llm_temperature=0.8;h.settings.llm_max_tokens=512
    saved=GenerationSnapshot.model_validate(job.payload)
    assert saved.temperature==0.2 and saved.max_tokens==1234


def test_multi_level_reply_missing_a_level_gets_one_repair_call():
    levelled = lambda *names: json.dumps({**output(), "criteria": [{**c, "level": name} for name in names for c in output()["criteria"]]})
    source = GenerationSnapshot.model_validate({**snapshot().model_dump(), "brief": {**brief(), "levels": LEVELS}})
    # The first reply stops after junior; the repair names the missing level and the full reply is kept.
    provider = MockProvider([levelled("junior"), levelled("junior", "senior")])
    result = agent.draft(context(), source, provider=provider)
    assert result["model_calls"] == 2 and {c["level"] for c in result["proposal"]["criteria"]} == {"junior", "senior"}
    repair = provider.calls[1][1][-1]["content"]
    assert "Missing: senior" in repair and provider.calls[1][1][-2]["role"] == "user"
    # A second incomplete reply fails the job; there is no third call.
    provider = MockProvider([levelled("junior"), levelled("senior")])
    with pytest.raises(ProviderError):
        agent.draft(context(), source, provider=provider)
    assert len(provider.calls) == 2
    # A single-level scorecard labelled with a level gets the one retry too, told to leave levels empty.
    provider = MockProvider([levelled("junior"), json.dumps(output())])
    assert agent.draft(context(), snapshot(), provider=provider)["model_calls"] == 2
    assert "leave every criterion's level empty" in provider.calls[1][1][-1]["content"]


def test_rejected_reply_records_which_rule_failed_and_where(monkeypatch):
    finished = []

    class Observed:
        def __init__(self, *args): pass
        def record_response(self, *args): pass
        def finish(self, *args, validation_errors=None): finished.append(validation_errors)

    monkeypatch.setattr(agent_client, "CallContext", Observed)
    source = GenerationSnapshot.model_validate({**snapshot().model_dump(), "brief": {**brief(), "levels": LEVELS}})
    reply = {**output(), "criteria": [{**c, "level": name} for name in ("junior", "senior") for c in output()["criteria"]]}
    near = json.loads(json.dumps(reply)); near["criteria"][3]["weight"] = str(Decimal(near["criteria"][3]["weight"]) - 1)
    # A level one point off 100 is settled on its heaviest criterion, so the draft is kept.
    assert agent.draft(context(), source, provider=MockProvider([json.dumps(near)]))["model_calls"] == 1
    finished.clear()
    reply["criteria"][3]["weight"] = "1.00"   # senior far from 100: recorded and retried, then failed
    with pytest.raises(agent.ProviderError):
        agent.draft(context(), source, provider=MockProvider([json.dumps(reply)] * 2))
    assert finished == [[{"type": "weights_not_100", "path": ["criteria", "senior"]}]] * 2  # the reply and its retry
    assert safe_validation_errors(finished[0]) == finished[0]


@pytest.mark.parametrize("change,expected", [
    ("duplicate", [{"type": "duplicate_name", "path": ["criteria", 1, "name"]}]),
    ("anchors", [{"type": "missing_anchor", "path": ["criteria", 0, "anchors"]}]),
    ("too_long", [{"type": "string_too_long", "path": ["criteria", 0, "name"]}]),
])
def test_rejection_codes_are_value_free_and_point_at_the_criterion(change, expected):
    data = output()
    if change == "duplicate": data["criteria"][1]["name"] = "python FUNDAMENTALS"
    if change == "anchors": data["criteria"][0]["anchors"].pop()
    if change == "too_long": data["criteria"][0]["name"] = "x" * 201
    raw = json.dumps(data)
    with pytest.raises(ValidationError) as caught:
        Proposal.model_validate_json(raw)
    found = agent.rejection(caught.value, raw)
    assert found == expected and safe_validation_errors(found) == expected
    assert "python" not in json.dumps(found).casefold()
