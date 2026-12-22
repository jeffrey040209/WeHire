"""Custom DISC calculations and isolated commentary; synthetic providers only."""
from collections import Counter
from copy import deepcopy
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
from app.schemas.disc_report import DiscReportSnapshot, DiscCommentary
from app.services import disc_scoring, disc_reports, disc_questionnaire, candidate_vacancies, jobs
from app.workers.process_jobs import Worker


def commentary():
    return {"overview":"Your responses suggest you may enjoy structured work with space to consider details. This is a reflection on your reported preferences, rather than a measure of skill.",
        "work_preferences":["You may prefer clear expectations.","You may enjoy checking details before deciding."],
        "career_exploration":[{"theme":"Organising and checking information","factors":["I"],
            "activities":["Maintaining organised records.","Reviewing information for completeness."],
            "example_roles":["Project coordinator","Documentation specialist"],"illustrative_only":True}],
        "reflection_questions":["Which of these activities do you actually enjoy?"],"self_reflection_only":True}


def scores(answers=None):
    return disc_scoring.calculate(answers or payload()["answers"],disc_questionnaire.definition())


def snapshot():
    return DiscReportSnapshot(submission_id=1,application_id=1,configuration_id=1,source_revision=1,
        method_id="wehire-disc-classic-v1",scores=scores(),model="synthetic",base_url="https://example.test/v1",
        temperature=0.1,max_tokens=2000,timeout_seconds=30)


def test_key_matches_the_current_questionnaire_only():
    current=disc_questionnaire.definition();assert current["questionnaire_id"]=="wehire-disc-3"
    assert [g["statements"] for g in current["groups"]]==[[x["text"] for x in g["statements"]] for g in disc_scoring.mapping()["groups"]]
    assert scores()["method_id"]=="wehire-disc-classic-v1" and scores()["method"]=="classic"
    with pytest.raises(ValueError):disc_scoring.calculate(payload()["answers"],{**current,"questionnaire_id":"wehire-disc-1"})


def test_classic_key_scores_most_and_least_separately():
    key=disc_scoring.mapping();items=[x for g in key["groups"] for x in g["statements"]]
    assert len(key["groups"])==28 and len(items)==112
    assert Counter(x["most"] for x in items)=={"D":27,"I":28,"S":26,"C":24,"N":7}
    assert Counter(x["least"] for x in items)=={"D":27,"I":26,"S":27,"C":26,"N":6}
    word={x["word"]:x for x in items}
    assert (word["Good natured"]["most"],word["Good natured"]["least"])==("S","N")
    assert (word["Calm"]["most"],word["Calm"]["least"])==("N","S")
    assert (word["Original"]["most"],word["Original"]["least"])==("N","D")
    assert word["Calm"]["text"]=="I stay calm when things get hectic"
    # Candidates see sentences only: no source word or factor leaks into the questionnaire.
    assert all(isinstance(text,str) for g in disc_questionnaire.definition()["groups"] for text in g["statements"])


def test_classic_counts_norm_levels_and_ranks():
    value=scores()
    assert value["counts"]=={"most":{"D":6,"I":13,"S":2,"C":7,"N":0},"least":{"D":4,"I":2,"S":10,"C":8,"N":4}}
    graphs={g:{x["factor"]:(x["raw"],x["position"],x["level"]) for x in rows} for g,rows in value["graphs"].items()}
    assert graphs["most"]=={"D":(6,"4.73",5),"I":(13,"6.47",7),"S":(2,"1.05",2),"C":(7,"4.76",5)}
    assert graphs["least"]=={"D":(4,"6.15",7),"I":(2,"6.28",7),"S":(10,"0.61",1),"C":(8,"3.42",4)}
    assert graphs["difference"]=={"D":(2,"5.58",6),"I":(11,"6.51",7),"S":(-8,"1.08",2),"C":(-1,"4.09",5)}
    assert value["rank_groups"]==[["I"],["D"],["C"],["S"]] and value["high_factors"]==["I","D","C"]
    assert {x["factor"]:(x["net"],x["level"]) for x in value["factors"]}=={"D":(2,6),"I":(11,7),"S":(-8,2),"C":(-1,5)}
    assert not value["validated"] and value["custom_method"] and not value["balanced"]
    # Interpolation between printed chart values; a value on a band boundary sits in the band below.
    assert disc_scoring.position([[0,0],[4,2]],1)==Fraction(1,2)
    assert (disc_scoring.level(Fraction(4)),disc_scoring.level(Fraction(401,100)),disc_scoring.level(0))==(4,5,1)
    with pytest.raises(ValueError,match="outside"):disc_scoring.position([[0,0],[4,2]],5)


def test_classic_profiles_random_answers_and_invalid_keys():
    key=disc_scoring.mapping()
    def leaning(most,least):
        answers=[]
        for g in key["groups"]:
            st=g["statements"];m=next((i for i,x in enumerate(st) if x["most"]==most),next(i for i,x in enumerate(st) if x["most"]!="N"))
            answers.append({"group":g["group"],"most_like":m,"least_like":next((i for i,x in enumerate(st) if x["least"]==least and i!=m),next(i for i in range(4) if i!=m))})
        return scores(answers)
    for most,least in (("D","S"),("I","C"),("S","D"),("C","I")):
        value=leaning(most,least);levels={x["factor"]:x["level"] for x in value["graphs"]["difference"]}
        assert value["rank_groups"][0]==[most] and levels[most]==7 and levels[least]==1
    rng=random.Random(2026)
    for _ in range(80):
        answers=[]
        for n in range(1,29):
            most,least=rng.sample(range(4),2);answers.append({"group":n,"most_like":most,"least_like":least})
        value=scores(answers)
        assert sum(value["counts"]["most"].values())==sum(value["counts"]["least"].values())==28
        assert all(1<=x["level"]<=7 for rows in value["graphs"].values() for x in rows)
        assert value==scores(list(reversed(answers)))
    changed=deepcopy(key);changed["groups"][0]["statements"][0]["text"]="changed wording"
    with pytest.raises(ValueError,match="statement mapping"):disc_scoring.calculate(payload()["answers"],disc_questionnaire.definition(),changed)
    changed=deepcopy(key);changed["groups"][0]["statements"][0]["most"]="X"
    with pytest.raises(ValueError,match="Invalid DISC factor"):disc_scoring.calculate(payload()["answers"],disc_questionnaire.definition(),changed)
    # Moving one Most choice from I to N leaves the I chart's range one longer than the key.
    changed=deepcopy(key);changed["groups"][0]["statements"][0]["most"]="N"
    with pytest.raises(ValueError,match="norm table"):disc_scoring.calculate(payload()["answers"],disc_questionnaire.definition(),changed)


def test_agent_one_call_one_retry_and_no_private_context():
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
    assert provider.calls==2  # one retry, never a third call


def test_legacy_reads_never_queue_or_write_and_manual_request_is_scoped(harness,monkeypatch):
    h=harness;app,_,head=setup(h,monkeypatch)
    monkeypatch.setattr(disc_reports,"get_settings",lambda:h.settings)
    submission=store.add(h.db,application_id=app.id,configuration_id=disc_questionnaire.documents.context(h.db,app)[1].id,
        submitted_by=h.users["bob"].id,questionnaire_id="wehire-disc-3",idempotency_key="legacy-disc-response",
        questionnaire=disc_questionnaire.definition(),answers=payload()["answers"]);h.db.commit()
    before=h.db.scalar(select(func.count()).select_from(ProcessingJob))
    response=h.client.get(f"/applications/{app.id}/disc-questionnaire");assert response.status_code==200
    # A response saved without a report gets a read-only preview from the current key.
    assert response.json()["submission"]["scores"]==scores()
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
    assert jobs.scope_valid(h.db,job) and job.payload["method_id"]=="wehire-disc-classic-v1"
    report=h.db.scalar(select(BuiltinDiscReport));assert report.mapping["questionnaire_id"]=="wehire-disc-3"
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


def test_schema_asks_for_overview_only_and_old_career_themes_are_dropped_on_read():
    schema=disc_profile.commentary_schema()
    assert set(schema["properties"])=={"overview","self_reflection_only"} and "$defs" not in schema
    # Saved reports from before the change still carry career themes; they read cleanly without them.
    legacy=DiscCommentary.model_validate(commentary())
    assert "career_exploration" not in legacy.model_dump() and legacy.work_preferences
    assert disc_profile.validate_commentary(legacy) is legacy


def test_agent_asks_for_overview_only_without_job_titles():
    seen=[];body={"overview":commentary()["overview"],"self_reflection_only":True}
    snap=snapshot().model_copy(update={"scores":{"rank_groups":[["D"],["S"],["I"],["C"]]}})
    class Provider:
        def generate(self,snap,messages,context):seen.append(messages);return json.dumps(body)
    result=disc_profile.run(SimpleNamespace(check=lambda:None),snap,provider=Provider())
    prompt=seen[0][1]["content"]
    assert 'allowed_factors' not in prompt and 'career_exploration' not in prompt and '"overview"' in prompt
    assert "Do not suggest job titles" in disc_profile.SYSTEM_PROMPT
    assert "career_exploration" not in result["commentary"]
    assert len(seen)==1 and result["model_calls"]==1


def test_worker_fails_numeric_commentary_without_repairs(queue,monkeypatch):
    q=queue;vid,uid=prepare(q)
    q.settings.llm_api_key=SecretStr("synthetic-only")
    monkeypatch.setattr(disc_reports,"get_settings",lambda:q.settings)
    body={"overview":"Your responses suggest Dominance at 72% shapes how you take decisions at work.","self_reflection_only":True};calls=[]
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
    assert "no method notes, validation notices" in seen[0]["content"]
    assert "Use **bold** around 2–4 short key phrases" in seen[0]["content"]
    assert "Do not name the DISC factors" in seen[0]["content"] and "concrete examples of everyday work moments" in seen[0]["content"]
    assert "plain, everyday English" in seen[0]["content"]
    assert "Never recommend hiring" in seen[0]["content"]
    assert "level 7 very strong" in seen[0]["content"] and "6.38 sits low in level 7" in seen[0]["content"]
