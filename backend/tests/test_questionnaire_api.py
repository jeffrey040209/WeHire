"""Questionnaire API, immutable persistence and assigned-staff boundaries; no live LLM."""
import json
from types import SimpleNamespace
import pytest
from sqlalchemy import select,func
from pydantic import SecretStr
from test_auth import harness,ORIGIN
from test_vacancies import created,approve,headers
from app.crud import jobs as job_store
from app.models import Questionnaire,QuestionnaireItem,ProcessingJob,VacancyAssignment,JobResult,AuditEvent
from app.schemas.questionnaire import QuestionnaireSnapshot,PublishRequest
from app.services import questionnaires as service,jobs


def setup(h,monkeypatch):
    vacancy,version,head=created(h,with_scorecard=True)
    assert approve(h,vacancy,version,head).status_code==200
    h.settings.dashscope_api_key=SecretStr("synthetic-key")
    monkeypatch.setattr(service,"get_settings",lambda:h.settings)
    base=f"/staff/vacancies/{vacancy['id']}/versions/{version['id']}"
    return vacancy,version,head,base


def enqueue(h,base,head,key="question-request-001",body=None):
    return h.client.post(base+"/questionnaire-jobs",headers={**head,"Idempotency-Key":key},json=body or {})


def save_draft(h,job_id):
    job=job_store.get(h.db,job_id)
    snap=QuestionnaireSnapshot.model_validate(job.payload)
    result={"configuration_id":snap.configuration_id,"source_revision":snap.source_revision,
        "draft":{"questions":[{"rule_id":r.rule_id,"question":"Can you confirm the stated requirement?"} for r in snap.rules],"review_flags":[]},
        "provider":snap.provider,"model":snap.model,"model_calls":1}
    saved=service.finish(h.db,job,result)
    h.db.commit()
    return saved["questionnaire_id"]


@pytest.mark.parametrize("approver", ["hr", "manager"])
def test_questionnaire_generation_revision_publish_and_history(harness,monkeypatch,approver):
    h=harness;vacancy,version,head,base=setup(h,monkeypatch)
    first=enqueue(h,base,head);assert first.status_code==202,first.text
    identifier=first.json()["id"]
    assert enqueue(h,base,head).json()["id"]==identifier
    assert enqueue(h,base,head,body={"instruction":"change"}).status_code==422
    assert enqueue(h,base,head,body={"parent_questionnaire_id":999,"instruction":"change"}).status_code==409
    record=job_store.get(h.db,identifier)
    snapshot=QuestionnaireSnapshot.model_validate(record.payload)
    assert snapshot.rules and record.application_id is None
    assert set(record.payload).isdisjoint({"candidate_id","answers","resume","prompt_version","schema_version"})
    qid=save_draft(h,identifier)
    revised=enqueue(h,base,head,"question-revision-001",{"parent_questionnaire_id":qid,"instruction":"Simpler wording"})
    assert revised.status_code==202,revised.text
    snap=job_store.get(h.db,revised.json()["id"]).payload
    assert snap["previous_draft"]["questions"][0]["rule_id"]==snapshot.rules[0].rule_id
    other=save_draft(h,revised.json()["id"])
    h.db.add(VacancyAssignment(user_id=h.users["manager"].id,vacancy_id=vacancy["id"]));h.db.commit()
    head=headers(h,approver)
    assert h.client.get(base+"/questionnaires").json()["can_publish"] is True
    path=base+f"/questionnaires/{qid}/publish"
    assert h.client.post(path,headers={"Origin":ORIGIN},json={"review_confirmed":True}).status_code==403
    assert h.client.post(path,headers=head,json={"review_confirmed":False}).status_code==422
    published=h.client.post(path,headers=head,json={"review_confirmed":True})
    assert published.status_code==200,published.text
    assert published.json()["published_id"]==qid
    assert next(q for q in published.json()["questionnaires"] if q["id"]==qid)["published_by"]==h.users[approver].id
    assert h.client.post(path,headers=head,json={"review_confirmed":True}).status_code==200
    assert h.client.post(base+f"/questionnaires/{other}/publish",headers=head,json={"review_confirmed":True}).status_code==409
    assert enqueue(h,base,head,"question-after-publication").status_code==409
    # A retry of the original enqueue still returns its original receipt after publication.
    assert enqueue(h,base,headers(h)).json()["id"]==identifier
    assert h.db.scalar(select(func.count()).select_from(Questionnaire))==2
    assert h.db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.action=="questionnaire.published"))==1
    item=h.db.scalar(select(QuestionnaireItem).where(QuestionnaireItem.questionnaire_id==qid))
    item.question="Changed"
    with pytest.raises(ValueError,match="immutable"):h.db.flush()
    h.db.rollback()


def test_questionnaire_scope_csrf_draft_and_missing_rules(harness,monkeypatch):
    h=harness;v,c,head,base=setup(h,monkeypatch)
    h.client.cookies.clear()
    assert h.client.get(base+"/questionnaires").status_code==401
    headers(h,"bob")
    assert h.client.get(base+"/questionnaires").status_code==403
    headers(h,"manager")
    assert h.client.get(base+"/questionnaires").status_code==404
    head=headers(h)
    assert enqueue(h,base,{"Origin":ORIGIN}).status_code==403
    assert enqueue(h,base,head,body={"candidate_id":1}).status_code==422
    assert h.client.get(base+"/questionnaire-jobs/999999").status_code==404
    v2,c2,head2=created(h)
    base2=f"/staff/vacancies/{v2['id']}/versions/{c2['id']}"
    assert enqueue(h,base2,head2).status_code==409
    assert h.client.post(base+"/questionnaire-jobs",headers={**head2,"Idempotency-Key":"short"},json={}).status_code==422


def test_stale_questionnaire_cannot_publish_and_finish_rolls_back(harness,monkeypatch):
    h=harness;v,c,head,base=setup(h,monkeypatch)
    jobid=enqueue(h,base,head).json()["id"]
    qid=save_draft(h,jobid)
    # Source availability is rechecked, not trusted from the browser.
    response=h.client.post(f"/staff/vacancies/{v['id']}/archive",headers=head)
    assert response.status_code==200,response.text
    assert h.client.get(base+"/questionnaires").json()["source_active"] is False
    assert h.client.post(base+f"/questionnaires/{qid}/publish",headers=head,json={"review_confirmed":True}).status_code==409
    assert enqueue(h,base,head,"question-archived-001").status_code==409


def test_postgresql_history_guards_and_rule_scope(harness,monkeypatch):
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError
    h=harness
    if h.db.bind.dialect.name!="postgresql":pytest.skip("PostgreSQL trigger checks")
    v,c,head,base=setup(h,monkeypatch)
    identifier=enqueue(h,base,head).json()["id"];qid=save_draft(h,identifier)
    item=h.db.scalar(select(QuestionnaireItem).where(QuestionnaireItem.questionnaire_id==qid))
    for statement,params in [
        ("UPDATE questionnaire_items SET question='Changed' WHERE id=:id",{"id":item.id}),
        ("DELETE FROM questionnaire_items WHERE id=:id",{"id":item.id}),
        ("DELETE FROM questionnaires WHERE id=:id",{"id":qid}),
    ]:
        with pytest.raises(IntegrityError):
            with h.db.begin_nested():h.db.execute(text(statement),params)
    assert h.client.post(base+f"/questionnaires/{qid}/publish",headers=head,json={"review_confirmed":True}).status_code==200
    with pytest.raises(IntegrityError):
        with h.db.begin_nested():h.db.execute(text("UPDATE questionnaires SET published_by=published_by WHERE id=:id"),{"id":qid})
    with pytest.raises(IntegrityError):
        with h.db.begin_nested():h.db.execute(text("INSERT INTO questionnaire_items(questionnaire_id,configuration_id,rule_id,kind,question) VALUES (:q,:c,:r,'question','Added')"),{"q":qid,"c":c["id"],"r":item.rule_id})


def test_review_flags_publish_as_unresolved_and_cross_configuration_rejected(harness,monkeypatch):
    from sqlalchemy.exc import IntegrityError
    h=harness;v,c,head,base=setup(h,monkeypatch)
    jid=enqueue(h,base,head).json()["id"];job=job_store.get(h.db,jid)
    snap=QuestionnaireSnapshot.model_validate(job.payload)
    result={"configuration_id":c["id"],"source_revision":snap.source_revision,"draft":{"questions":[],"review_flags":[{"rule_id":r.rule_id,"reason":"Compound requirement: HR review needed"} for r in snap.rules]},"provider":snap.provider,"model":snap.model,"model_calls":1}
    saved=service.finish(h.db,job,result);h.db.commit();qid=saved["questionnaire_id"]
    published=h.client.post(base+f"/questionnaires/{qid}/publish",headers=head,json={"review_confirmed":True})
    assert published.status_code==200,published.text
    items=published.json()["questionnaires"][0]["items"]
    assert items[0]["kind"]=="review_flag" and items[0]["question"] is None
    # The DB composite foreign key rejects a rule linked to the wrong configuration.
    v2,c2,head2=created(h,with_scorecard=True)
    assert approve(h,v2,c2,head2).status_code==200
    base2=f"/staff/vacancies/{v2['id']}/versions/{c2['id']}"
    jid2=enqueue(h,base2,head2,"question-second-config").json()["id"]
    qid2=save_draft(h,jid2)
    with pytest.raises(IntegrityError):
        with h.db.begin_nested():
            h.db.add(QuestionnaireItem(questionnaire_id=qid2,configuration_id=c2["id"],rule_id=snap.rules[0].rule_id,kind="question",question="Cross configuration?"));h.db.flush()


def test_configuration_without_rules_does_not_enqueue(harness,monkeypatch):
    from test_vacancies import scorecard,seed_scorecard
    h=harness
    vacancy,version,head=created(h)
    payload=scorecard();payload["mandatory_rules"]=[]
    saved=seed_scorecard(h.db,vacancy["id"],version["id"],h.users["hr"].id,payload)
    version=saved["versions"][0]
    assert approve(h,vacancy,version,head).status_code==200
    h.settings.dashscope_api_key=SecretStr("synthetic-key")
    monkeypatch.setattr(service,"get_settings",lambda:h.settings)
    base=f"/staff/vacancies/{vacancy['id']}/versions/{version['id']}"
    assert enqueue(h,base,head).status_code==422
    assert h.db.scalar(select(func.count()).select_from(ProcessingJob))==0


def test_split_rule_items_have_distinct_ids_and_publish_together(harness,monkeypatch):
    from test_vacancies import scorecard,seed_scorecard
    h=harness;vacancy,version,head=created(h)
    payload=scorecard();payload["mandatory_rules"]=[{"name":"Work arrangement","requirement":"Accept full-time work AND onsite work in Maluri, Cheras."}]
    saved=seed_scorecard(h.db,vacancy["id"],version["id"],h.users["hr"].id,payload)
    version=saved["versions"][0];assert approve(h,vacancy,version,head).status_code==200
    h.settings.dashscope_api_key=SecretStr("synthetic-key");monkeypatch.setattr(service,"get_settings",lambda:h.settings)
    base=f"/staff/vacancies/{vacancy['id']}/versions/{version['id']}"
    jobid=enqueue(h,base,head).json()["id"];job=job_store.get(h.db,jobid);snap=QuestionnaireSnapshot.model_validate(job.payload)
    rule=snap.rules[0].rule_id
    result={"configuration_id":version["id"],"source_revision":snap.source_revision,"draft":{"questions":[
        {"rule_id":rule,"question":"Can you accept full-time work?","combination":"all"},
        {"rule_id":rule,"question":"Can you work onsite in Maluri, Cheras?","combination":"all"}],"review_flags":[]},"provider":snap.provider,"model":snap.model,"model_calls":1}
    saved=service.finish(h.db,job,result);h.db.commit();qid=saved["questionnaire_id"]
    response=h.client.get(base+"/questionnaires");items=response.json()["questionnaires"][0]["items"]
    assert len(items)==2 and len({item["id"] for item in items})==2
    assert [item["position"] for item in items]==[1,2]
    assert {item["rule_id"] for item in items}=={rule}
    assert {item["combination"] for item in items}=={"all"}
    revision=enqueue(h,base,head,"split-rule-revision",{"parent_questionnaire_id":qid,"instruction":"Make wording concise"})
    assert revision.status_code==202
    old=job_store.get(h.db,revision.json()["id"]).payload["previous_draft"]
    assert len(old["questions"])==2 and old["questions"][1]["combination"]=="all"
    assert h.client.post(base+f"/questionnaires/{qid}/publish",headers=head,json={"review_confirmed":True}).status_code==200
    assert len(h.client.get(base+"/questionnaires").json()["questionnaires"][0]["items"])==2


def test_questionnaire_publication_requires_assigned_staff_even_for_admin(harness,monkeypatch):
    h=harness;v,c,head,base=setup(h,monkeypatch)
    qid=save_draft(h,enqueue(h,base,head).json()["id"])
    path=base+f"/questionnaires/{qid}/publish"
    for name in ("bob","carol"):
        candidate=headers(h,name)
        assert h.client.post(path,headers=candidate,json={"review_confirmed":True}).status_code==403
    h.users["manager"].is_admin=True
    h.db.commit()
    manager=headers(h,"manager")
    assert h.client.post(path,headers=manager,json={"review_confirmed":True}).status_code==404
    assert h.client.get(base+"/questionnaires").status_code==404
    # Assignment grants access; revocation must remove it again before publication.
    assignment=VacancyAssignment(user_id=h.users["manager"].id,vacancy_id=v["id"])
    h.db.add(assignment);h.db.commit()
    assert h.client.get(base+"/questionnaires").json()["can_publish"] is True
    assignment.deleted_at=job_store.clock(h.db);h.db.commit()
    assert h.client.post(path,headers=manager,json={"review_confirmed":True}).status_code==404
    assert h.db.scalar(select(Questionnaire).where(Questionnaire.id==qid)).status=="draft"
