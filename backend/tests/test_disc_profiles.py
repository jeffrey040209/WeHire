"""Custom DISC calculations and isolated commentary; synthetic providers only."""
from collections import Counter
from copy import deepcopy
from decimal import Decimal
from fractions import Fraction
import json
import random
from types import SimpleNamespace
import pytest
from pydantic import SecretStr
from sqlalchemy import select, func
from test_auth import harness  # noqa: F401
from test_documents import setup
from test_disc_questionnaire import payload
from test_candidate_vacancies_postgresql import prepare
from test_jobs_postgresql import queue  # noqa: F401
from test_admin_concurrency import isolated_admin_engine  # noqa: F401
from app.agents import disc_profile
from app.agents.model_client import AlibabaProvider, ProviderError
from app.crud import disc as store, jobs as job_store
from app.models import User, ProcessingJob, LLMCall, ScreeningResult, ScreeningRecommendation, RecruitmentRun
from app.models.disc import BuiltinDiscReport
from app.schemas.disc import DiscSubmissionInput
from app.schemas.disc_report import DiscReportSnapshot, DiscCommentary, DiscFactorValidationError
from app.agents.assessment_common import feedback
from app.services.llm_calls import safe_validation_errors
from app.services import disc_scoring, disc_reports, disc_questionnaire, candidate_vacancies, jobs
from app.workers.process_jobs import Worker


def commentary():
    return {"overview":"Your responses suggest you may enjoy structured work with space to consider details. This is a reflection on your reported preferences, rather than a measure of skill.",
        "work_preferences":["You may prefer clear expectations.","You may enjoy checking details before deciding."],
        "career_exploration":[{"theme":"Organising and checking information","factors":["C"],
            "activities":["Maintaining organised records.","Reviewing information for completeness."],
            "example_roles":["Project coordinator","Documentation specialist"],"illustrative_only":True}],
        "reflection_questions":["Which of these activities do you actually enjoy?"],"self_reflection_only":True}


def scores(answers=None):
    return disc_scoring.calculate(answers or payload()["answers"],disc_questionnaire.definition())


def snapshot():
    return DiscReportSnapshot(submission_id=1,application_id=1,configuration_id=1,source_revision=1,
        method_id="wehire-disc-custom-v3",scores=scores(),model="synthetic",base_url="https://example.test/v1",
        temperature=0.1,max_tokens=2000,timeout_seconds=30)


def test_key_matches_the_current_questionnaire_only():
    current=disc_questionnaire.definition();assert current["questionnaire_id"]=="wehire-disc-2"
    assert [g["statements"] for g in current["groups"]]==[[x["text"] for x in g["statements"]] for g in disc_scoring.mapping()["groups"]]
    assert scores()["method_id"]=="wehire-disc-custom-v3"
    with pytest.raises(ValueError):disc_scoring.calculate(payload()["answers"],{**current,"questionnaire_id":"wehire-disc-1"})


def test_mapping_offers_each_factor_once_per_group():
    mapping=disc_scoring.mapping();assert len(mapping["groups"])==28
    items=[item for group in mapping["groups"] for item in group["statements"]]
    assert len(items)==112 and Counter(item["factor"] for item in items)=={"D":28,"I":28,"S":28,"C":28}
    assert all(sorted(x["factor"] for x in group["statements"])==["C","D","I","S"] for group in mapping["groups"])
    group=mapping["groups"][7];assert [x["factor"] for x in group["statements"]]==["I","S","C","D"]
    assert next(x for x in items if x["text"]=="I have a great deal of will power")["factor"]=="D"
    assert next(x for x in items if x["text"]=="Accuracy is very important to me")["factor"]=="C"


def test_exact_counts_formula_percentages_and_ties():
    value=scores();rows={x["factor"]:x for x in value["factors"]}
    assert sum(Decimal(x["percentage"]) for x in rows.values())==100
    assert sum(x["most"] for x in rows.values())==sum(x["least"] for x in rows.values())==28
    assert {f:(x["most"],x["least"],x["opportunities"]) for f,x in rows.items()}=={"D":(6,7,28),"I":(7,6,28),"S":(7,9,28),"C":(8,6,28)}
    assert {f:x["percentage"] for f,x in rows.items()}=={"D":"24.11","I":"25.89","S":"23.21","C":"26.79"}
    assert value["rank_groups"]==[["C"],["I"],["D"],["S"]]
    weights={f:Fraction(x["opportunities"]+x["net"],2*x["opportunities"]) for f,x in rows.items()}
    assert weights["C"]==Fraction(30,56) and sum(weights.values())==2
    # Alternating D-most/I-least and I-most/D-least cancels out: every factor ties at 25%.
    factors={g["group"]:[x["factor"] for x in g["statements"]] for g in disc_scoring.mapping()["groups"]}
    tied=[{"group":n,"most_like":factors[n].index("D" if n%2 else "I"),"least_like":factors[n].index("I" if n%2 else "D")} for n in range(1,29)]
    value=scores(tied)
    assert value["balanced"] and value["rank_groups"]==[["D","I","S","C"]] and {x["percentage"] for x in value["factors"]}=={"25.00"}
    assert not value["validated"] and value["custom_method"]


def test_deterministic_rounding_random_responses_and_invalid_mapping():
    rng=random.Random(2026)
    for _ in range(120):
        answers=[]
        for n in range(1,29):
            most,least=rng.sample(range(4),2);answers.append({"group":n,"most_like":most,"least_like":least})
        value=scores(answers)
        assert sum(Decimal(x["percentage"]) for x in value["factors"])==100
        assert all(0<=Decimal(x["percentage"])<=100 for x in value["factors"])
        assert value==scores(list(reversed(answers)))
    key=deepcopy(disc_scoring.mapping());key["groups"][0]["statements"][0]["text"]="changed wording"
    with pytest.raises(ValueError):disc_scoring.calculate(payload()["answers"],disc_questionnaire.definition(),key)
    key=deepcopy(disc_scoring.mapping());key["groups"][0]["statements"][2]["factor"]="S"
    with pytest.raises(ValueError,match="one statement to each factor"):disc_scoring.calculate(payload()["answers"],disc_questionnaire.definition(),key)


def test_agent_one_call_no_repairs_or_private_context():
    seen=[]
    class Provider:
        def generate(self,snap,messages,context):
            seen.append(messages);assert "resume" not in messages[1]["content"].lower()
            context.record_response({"usage":{"prompt_tokens":10,"completion_tokens":20,"total_tokens":30}})
            return json.dumps(commentary())
    result=disc_profile.run(SimpleNamespace(check=lambda:None),snapshot(),provider=Provider())
    assert len(seen)==1 and result["model_calls"]==1
    class BadProvider:
        calls=0
        def generate(self,*args):self.calls+=1;return "invalid JSON"
    provider=BadProvider()
    with pytest.raises(ProviderError):disc_profile.run(SimpleNamespace(check=lambda:None),snapshot(),provider=provider)
    assert provider.calls==1


def test_legacy_reads_never_queue_or_write_and_manual_request_is_scoped(harness,monkeypatch):
    h=harness;app,_,head=setup(h,monkeypatch)
    monkeypatch.setattr(disc_reports,"get_settings",lambda:h.settings)
    submission=store.add(h.db,application_id=app.id,configuration_id=disc_questionnaire.documents.context(h.db,app)[1].id,
        submitted_by=h.users["bob"].id,questionnaire_id="wehire-disc-2",idempotency_key="legacy-disc-response",
        questionnaire=disc_questionnaire.definition(),answers=payload()["answers"]);h.db.commit()
    before=h.db.scalar(select(func.count()).select_from(ProcessingJob))
    response=h.client.get(f"/applications/{app.id}/disc-questionnaire");assert response.status_code==200
    assert response.json()["submission"]["scores"]["custom_method"]
    assert h.db.scalar(select(func.count()).select_from(BuiltinDiscReport))==0
    assert h.db.scalar(select(func.count()).select_from(ProcessingJob))==before
    endpoint=f"/applications/{app.id}/disc-questionnaire/report-jobs"
    assert h.client.post(endpoint,headers={"Idempotency-Key":"missing-csrf"},json={}).status_code==403
    h.settings.llm_api_key=SecretStr("synthetic-only")
    result=h.client.post(endpoint,headers={**head,"Idempotency-Key":"manual-disc-profile"},json={})
    assert result.status_code==202,result.text
    assert result.json()["submission"]["report_job"]["status"]=="queued"
    repeated=h.client.post(endpoint,headers={**head,"Idempotency-Key":"manual-disc-profile"},json={})
    assert repeated.json()["submission"]["report_job"]["id"]==result.json()["submission"]["report_job"]["id"]
    job=job_store.get(h.db,result.json()["submission"]["report_job"]["id"])
    assert jobs.scope_valid(h.db,job)
    h.login("carol");assert h.client.get(f"/applications/{app.id}/disc-questionnaire").status_code==404


def test_candidate_owned_worker_accounting_and_screening_separation(queue,monkeypatch):
    q=queue;vid,uid=prepare(q)
    q.settings.llm_api_key=SecretStr("synthetic-only")
    monkeypatch.setattr(disc_reports,"get_settings",lambda:q.settings)
    seen=[]
    def generate(self,snap,messages,ctx):
        seen.append(messages)
        ctx.record_response({"model":snap.model,"usage":{"prompt_tokens":12,"completion_tokens":34,"total_tokens":46}})
        return json.dumps(commentary())
    monkeypatch.setattr(AlibabaProvider,"generate",generate)
    with q.sessions() as db:
        app_id=candidate_vacancies.apply(db,SimpleNamespace(user=db.get(User,uid)),vid).application_id
        result=disc_questionnaire.submit(db,app_id,uid,DiscSubmissionInput.model_validate(payload()),"automatic-disc-first")
        before=result["submission"]["scores"]
        identifier=result["submission"]["report_job"]["id"]
        assert job_store.get(db,identifier).requested_by_id==uid
    worker=Worker(sessions=q.sessions);worker.register();assert worker.tick()
    with q.sessions() as db:
        job=job_store.get(db,identifier);assert job.status=="succeeded",job.failure_code
        value=disc_questionnaire.view(db,app_id,uid)["submission"]
        assert value["scores"]==before and value["commentary"]["self_reflection_only"]
        rows=list(db.scalars(select(LLMCall).where(LLMCall.job_id==identifier)))
        assert len(rows)==1 and rows[0].agent_name=="disc_profile" and rows[0].total_tokens==46
        assert rows[0].validation_status=="passed"
        for model in [ScreeningResult,ScreeningRecommendation,RecruitmentRun]:
            assert db.scalar(select(func.count()).select_from(model))==0
        assert len(seen)==1


@pytest.mark.parametrize("ranks,expected",[
    ([["D"],["S"],["I"],["C"]],["D","S"]),
    ([["D"],["S","I"],["C"]],["D","S","I"]),
    ([["D","I","S"],["C"]],["D","I","S"]),
    ([["D","I","S","C"]],["D","I","S","C"]),
])
def test_factor_schema_matches_validator_including_ties(ranks,expected):
    value={"rank_groups":ranks}
    schema=disc_profile.commentary_schema(value)
    field=schema["$defs"]["CareerExploration"]["properties"]["factors"]
    assert field["items"]["enum"]==expected
    assert field["uniqueItems"] is True and field["minItems"]==field["maxItems"]==2
    body=commentary();body["career_exploration"][0]["factors"]=expected
    assert disc_profile.validate_commentary(DiscCommentary.model_validate(body),value)
    # Generating a scoped schema must not mutate the shared storage contract.
    assert DiscCommentary.model_json_schema()["$defs"]["CareerExploration"]["properties"]["factors"]["items"]["enum"]==["D","I","S","C"]


@pytest.mark.parametrize("factors,code,index",[
    (["I"],"disc_factor_not_allowed",0),
    (["D","C"],"disc_factor_not_allowed",1),
    (["D","D"],"disc_duplicate_factor",1),
])
def test_factor_diagnostics_preserve_only_codes_and_paths(factors,code,index):
    body=commentary();body["career_exploration"][0]["factors"]=factors
    with pytest.raises(DiscFactorValidationError) as error:
        disc_profile.validate_commentary(DiscCommentary.model_validate(body),{"rank_groups":[["D"],["S"],["I"],["C"]]})
    expected=[{"type":code,"path":["career_exploration",0,"factors",index]}]
    assert feedback(error.value)==expected
    assert safe_validation_errors(feedback(error.value))==expected


def test_agent_sends_explicit_allowed_factors_and_scoped_schema():
    seen=[];body=commentary();body["career_exploration"][0]["factors"]=["D","S"]
    snap=snapshot().model_copy(update={"scores":{"rank_groups":[["D"],["S"],["I"],["C"]]}})
    class Provider:
        def generate(self,snap,messages,context):seen.append(messages);return json.dumps(body)
    result=disc_profile.run(SimpleNamespace(check=lambda:None),snap,provider=Provider())
    prompt=seen[0][1]["content"]
    assert 'allowed_factors' in prompt and '["D", "S"]' in prompt
    assert '"enum": ["D", "S"]' in prompt and '"uniqueItems": true' in prompt
    assert '"enum": ["D", "I", "S", "C"]' not in prompt
    assert len(seen)==1 and result["model_calls"]==1


@pytest.mark.parametrize("factors,code,index",[
    (["S"],"disc_factor_not_allowed",0),
    (["C","C"],"disc_duplicate_factor",1),
])
def test_worker_records_specific_factor_failure_without_repairs(queue,monkeypatch,factors,code,index):
    q=queue;vid,uid=prepare(q)
    q.settings.llm_api_key=SecretStr("synthetic-only")
    monkeypatch.setattr(disc_reports,"get_settings",lambda:q.settings)
    body=commentary();body["career_exploration"][0]["factors"]=factors;calls=[]
    def generate(self,snap,messages,ctx):
        calls.append(messages)
        ctx.record_response({"model":snap.model,"usage":{"prompt_tokens":12,"completion_tokens":34,"total_tokens":46}})
        return json.dumps(body)
    monkeypatch.setattr(AlibabaProvider,"generate",generate)
    with q.sessions() as db:
        app_id=candidate_vacancies.apply(db,SimpleNamespace(user=db.get(User,uid)),vid).application_id
        result=disc_questionnaire.submit(db,app_id,uid,DiscSubmissionInput.model_validate(payload()),"disc-factor-failure")
        before=result["submission"]["scores"];identifier=result["submission"]["report_job"]["id"]
    worker=Worker(sessions=q.sessions);worker.register();assert worker.tick()
    with q.sessions() as db:
        job=job_store.get(db,identifier)
        assert job.status=="failed" and job.failure_code=="invalid_model_output" and job.attempts==1
        row=db.scalar(select(LLMCall).where(LLMCall.job_id==identifier))
        assert row.validation_errors==[{"type":code,"path":["career_exploration",0,"factors",index]}]
        assert row.total_tokens==46 and row.validation_status=="failed"
        value=disc_questionnaire.view(db,app_id,uid)["submission"]
        assert value["scores"]==before and value["commentary"] is None
        assert len(calls)==1 and db.scalar(select(func.count()).select_from(LLMCall).where(LLMCall.job_id==identifier))==1


def test_interpretation_prompt_allows_bold_without_repeating_method_notices():
    seen=[]
    body=commentary()
    body["overview"]="You tend to value **careful analysis** and **clear expectations**, with Compliance shaping your approach to decisions."
    body["work_preferences"][0]="You may prefer **clear expectations**."
    class Provider:
        def generate(self,snap,messages,context):
            seen.extend(messages)
            return json.dumps(body)
    result=disc_profile.run(SimpleNamespace(check=lambda:None),snapshot(),provider=Provider())
    assert result["commentary"]["overview"]==body["overview"]
    assert len(seen)==2 and result["model_calls"]==1
    assert "do not include methodological disclaimers" in seen[0]["content"]
    assert "Use **bold** around 2–4 short key phrases" in seen[0]["content"]
    assert "Never recommend hiring" in seen[0]["content"]


def test_career_themes_accept_roles_only_and_preserve_legacy_commentary():
    body=commentary()
    body.pop("work_preferences");body.pop("reflection_questions")
    group=body["career_exploration"][0]
    group.pop("activities")
    group["theme"]="Careers combining careful analysis (C) and persuasive communication (I)"
    group["factors"]=["C","I"]
    result=disc_profile.validate_commentary(DiscCommentary.model_validate(body),scores())
    assert result.work_preferences==[] and result.reflection_questions==[]
    assert result.career_exploration[0].activities==[]
    assert DiscCommentary.model_validate(commentary()).career_exploration[0].activities
    schema=disc_profile.commentary_schema(scores())
    assert "activities" not in schema["$defs"]["CareerExploration"]["properties"]
    assert "work_preferences" not in schema["properties"] and "reflection_questions" not in schema["properties"]
    assert schema["$defs"]["CareerExploration"]["properties"]["factors"]["minItems"]==2
    assert "omit activities" in disc_profile.SYSTEM_PROMPT
    assert "Each theme combines two different factors" in disc_profile.SYSTEM_PROMPT
