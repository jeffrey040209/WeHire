"""Owned 28-group DISC responses, fixed scores, no model calls and retired external upload paths."""
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
import pytest
from sqlalchemy import func, select
from test_auth import harness, ORIGIN  # noqa: F401
from test_documents import setup
from test_assessments import picture
from test_vacancies import headers
from test_candidate_vacancies_postgresql import prepare
from test_jobs_postgresql import queue  # noqa: F401
from test_admin_concurrency import isolated_admin_engine  # noqa: F401
from app.core.config import Settings
from app.services import disc_reports, disc_fit
from app.services import documents
from app.services.assessment_images import validate
from app.models import Administrator, ProcessingJob, User
from app.models.disc import BuiltinDiscDraft, BuiltinDiscSubmission
from app.schemas.disc import DiscSubmissionInput
from app.services import disc_questionnaire as service, assessments, candidate_vacancies
from app.db.soft_delete import soft_delete


@pytest.fixture(autouse=True)
def no_automatic_commentary(monkeypatch):
    monkeypatch.setattr(disc_reports,"get_settings",lambda:Settings(_env_file=None,llm_api_key=None))
    monkeypatch.setattr(disc_fit,"get_settings",lambda:Settings(_env_file=None,llm_api_key=None))


def payload():
    return {"questionnaire_id":"wehire-disc-3", "answers":[{"group":n,"most_like":0,"least_like":1} for n in range(1,29)]}


def submit(h, app_id, head, body=None, key="builtin-disc-first"):
    return h.client.post(f"/applications/{app_id}/disc-questionnaire/submissions",
        headers={**head,"Idempotency-Key":key},json=payload() if body is None else body)


def test_definition_and_complete_final_submission(harness,monkeypatch):
    h=harness;app,_,head=setup(h,monkeypatch)
    path=f"/applications/{app.id}/disc-questionnaire"
    initial=h.client.get(path);assert initial.status_code==200
    value=initial.json();groups=value["questionnaire"]["groups"]
    assert len(groups)==28 and [group["group"] for group in groups]==list(range(1,29))
    assert all(len(group["statements"])==4 for group in groups)
    assert groups[6]["statements"][0]=="People can easily tell how I feel"
    assert value["can_submit"] and value["submission"] is None
    before=h.db.scalar(select(func.count()).select_from(ProcessingJob))
    saved=submit(h,app.id,head);assert saved.status_code==201,saved.text
    value=saved.json();assert not value["can_submit"]
    assert value["submission"]["scoring_status"]=="custom_method" and value["submission"]["scores"]["custom_method"] is True
    assert len(value["submission"]["answers"])==28 and value["submission"]["groups"]==groups
    assert h.db.scalar(select(func.count()).select_from(ProcessingJob))==before
    retry=submit(h,app.id,head,{**payload(),"answers":list(reversed(payload()["answers"]))})
    assert retry.status_code==200 and retry.json()["replayed"]
    assert submit(h,app.id,head,key="new-key-no-retake").status_code==409
    changed=payload();changed["answers"][0]["most_like"]=2
    assert submit(h,app.id,head,changed).status_code==409
    completion=h.client.get(f"/applications/{app.id}/assessments").json()["completion"]
    assert completion["received"]["disc"] and completion["processing"]["disc"]=="awaiting_commentary"
    assert not completion["complete"] and "iq" in completion["missing"]
    contexts=h.client.get("/candidate/resume-contexts").json()["items"]
    context=next(row for row in contexts if row["application_id"]==app.id)
    assert context["can_submit_assessments"]=={"disc":False,"iq":True}


@pytest.mark.parametrize("change", ["missing","duplicate","same_choice","invalid_index","string_index","bool_index","extra_group","identity","scores","revision"])
def test_strict_validation(harness,monkeypatch,change):
    h=harness;app,_,head=setup(h,monkeypatch);body=payload()
    if change=="missing":body["answers"].pop()
    elif change=="duplicate":body["answers"][-1]["group"]=1
    elif change=="same_choice":body["answers"][0]["least_like"]=0
    elif change=="invalid_index":body["answers"][0]["most_like"]=4
    elif change=="string_index":body["answers"][0]["most_like"]="0"
    elif change=="bool_index":body["answers"][0]["most_like"]=True
    elif change=="extra_group":body["answers"].append({"group":29,"most_like":0,"least_like":1})
    elif change=="identity":body["candidate_user_id"]=h.users["carol"].id
    elif change=="scores":body["scores"]={"D":100}
    elif change=="revision":body["questionnaire_id"]="invented-questionnaire"
    response=submit(h,app.id,head,body)
    assert response.status_code==(409 if change=="revision" else 422),response.text
    assert h.db.scalar(select(func.count()).select_from(BuiltinDiscSubmission))==0


def test_permissions_csrf_and_staff_admin_access(harness,monkeypatch):
    h=harness;app,_,head=setup(h,monkeypatch);path=f"/applications/{app.id}/disc-questionnaire"
    assert h.client.post(path+"/submissions",json=payload(),headers={"Idempotency-Key":"no-csrf-key"}).status_code==403
    assert submit(h,app.id,{**head,"Origin":"https://untrusted.example"}).status_code==403
    assert submit(h,app.id,head).status_code==201
    h.login("carol");assert h.client.get(path).status_code==404
    csrf={"Origin":ORIGIN,"X-CSRF-Token":h.client.get("/auth/csrf").json()["csrf_token"]}
    assert submit(h,app.id,csrf).status_code==404
    h.login("manager");assert h.client.get(f"/staff/applications/{app.id}/assessments").status_code==404
    head=headers(h)
    view=h.client.get(f"/staff/applications/{app.id}/assessments");assert view.status_code==200,view.text
    assert view.json()["builtin_disc"]["answers"]==payload()["answers"]
    assert h.client.get(path).status_code==403
    assert submit(h,app.id,head).status_code==403
    h.db.add(Administrator(user_id=h.users["hr"].id));h.db.commit()
    assert h.client.get(f"/admin/applications/{app.id}/assessments").json()["builtin_disc"]["scores"]["validated"] is False
    h.client.cookies.clear();assert h.client.get(path).status_code==401


def test_external_disc_retired_but_legacy_reports_do_not_block_questionnaire(harness,monkeypatch):
    h=harness;app,_,head=setup(h,monkeypatch)
    configuration=documents.context(h.db,app)[1]
    # Seed a historical report; no retired upload route is used to create it.
    legacy=assessments.store.add_submission(h.db,application_id=app.id,configuration_id=configuration.id,
        kind="disc",provider="123test",uploaded_by=h.users["bob"].id,idempotency_key="legacy-disc")
    assessments.store.add_image(h.db,legacy.id,1,validate(picture(),"legacy.png"));h.db.commit()
    path=f"/applications/{app.id}/assessments"
    response=h.client.post(path+"/disc",headers=head,data={"provider":"123test"},
        files=[("files",("disc.png",picture(),"image/png"))])
    assert response.status_code==422
    with pytest.raises(documents.DocumentError) as error:
        assessments.upload(h.db,app.id,h.users["bob"].id,"disc","123test",[],"retired")
    assert error.value.status==410
    h.db.rollback()
    assert not h.client.get(path).json()["completion"]["received"]["disc"]
    assert h.client.get(f"/applications/{app.id}/disc-questionnaire").json()["can_submit"]
    assert submit(h,app.id,head).status_code==201
    listing=h.client.get(path).json()
    assert listing["completion"]["received"]["disc"]
    assert listing["items"][0]["id"]==legacy.id
    image=listing["items"][0]["images"][0]
    assert h.client.get(f"{path}/{legacy.id}/images/{image['id']}").content==picture()


def test_archived_builtin_response_cannot_be_replaced(harness,monkeypatch):
    h=harness;app,_,head=setup(h,monkeypatch);assert submit(h,app.id,head).status_code==201
    row=h.db.scalar(select(BuiltinDiscSubmission));soft_delete(h.db,row);h.db.commit()
    assert submit(h,app.id,head,key="after-archive").status_code==409
    assert not h.client.get(f"/applications/{app.id}/disc-questionnaire").json()["can_submit"]


def test_concurrent_builtin_submissions_store_one_response(queue):
    q=queue;vid,uid=prepare(q)
    with q.sessions() as db:
        app_id=candidate_vacancies.apply(db,SimpleNamespace(user=db.get(User,uid)),vid).application_id
    def send(_):
        with q.sessions() as db:return service.submit(db,app_id,uid,DiscSubmissionInput.model_validate(payload()),"concurrent-disc")
    with ThreadPoolExecutor(max_workers=4) as pool:responses=list(pool.map(send,range(4)))
    assert sum(not response["replayed"] for response in responses)==1
    with q.sessions() as db:
        assert db.scalar(select(func.count()).select_from(BuiltinDiscSubmission))==1


def save_draft(h, app_id, head, answers, questionnaire_id="wehire-disc-3"):
    return h.client.put(f"/applications/{app_id}/disc-questionnaire/draft", headers=head,
        json={"questionnaire_id":questionnaire_id,"answers":answers})


def test_unfinished_answers_resume_and_retire_on_submission(harness,monkeypatch):
    h=harness;app,_,head=setup(h,monkeypatch);path=f"/applications/{app.id}/disc-questionnaire"
    assert h.client.get(path).json()["draft"] is None
    partial=[{"group":3,"least_like":2},{"group":1,"most_like":0,"least_like":1}]
    saved=save_draft(h,app.id,head,partial);assert saved.status_code==200,saved.text
    assert saved.json()["answers"]==[{"group":1,"most_like":0,"least_like":1},{"group":3,"least_like":2}]
    assert saved.json()["saved_at"]
    # A later visit (new sign-in) sees the same unfinished answers.
    assert h.client.get(path).json()["draft"]["answers"]==saved.json()["answers"]
    assert save_draft(h,app.id,head,[{"group":2,"most_like":3}]).json()["answers"]==[{"group":2,"most_like":3}]
    assert h.db.scalar(select(func.count()).select_from(BuiltinDiscDraft))==1
    assert save_draft(h,app.id,head,[]).json()["answers"]==[]
    assert submit(h,app.id,head).status_code==201
    value=h.client.get(path).json();assert value["draft"] is None and value["submission"]
    assert h.db.scalar(select(BuiltinDiscDraft).execution_options(include_deleted=True)).deleted_at is not None
    late=save_draft(h,app.id,head,partial);assert late.status_code==409 and "final" in late.json()["detail"]


@pytest.mark.parametrize("answers,status", [
    ([{"group":1}],422),([{"group":1,"most_like":2,"least_like":2}],422),([{"group":29,"most_like":0}],422),
    ([{"group":1,"most_like":"0"}],422),([{"group":1,"most_like":0},{"group":1,"least_like":1}],422),
    ([{"group":n,"most_like":0} for n in range(1,30)],422),([{"group":1,"most_like":0,"scores":{"D":1}}],422)])
def test_draft_validation(harness,monkeypatch,answers,status):
    h=harness;app,_,head=setup(h,monkeypatch)
    assert save_draft(h,app.id,head,answers).status_code==status
    assert save_draft(h,app.id,head,[{"group":1,"most_like":0}],"invented").status_code==409
    assert h.db.scalar(select(func.count()).select_from(BuiltinDiscDraft))==0


def test_draft_is_owned_and_csrf_protected(harness,monkeypatch):
    h=harness;app,_,head=setup(h,monkeypatch);path=f"/applications/{app.id}/disc-questionnaire/draft"
    body={"questionnaire_id":"wehire-disc-3","answers":[{"group":1,"most_like":0}]}
    assert h.client.put(path,json=body).status_code==403
    assert save_draft(h,app.id,head,body["answers"]).status_code==200
    h.login("carol");csrf={"Origin":ORIGIN,"X-CSRF-Token":h.client.get("/auth/csrf").json()["csrf_token"]}
    assert h.client.put(path,json=body,headers=csrf).status_code==404
    assert h.client.get(f"/applications/{app.id}/disc-questionnaire").status_code==404
