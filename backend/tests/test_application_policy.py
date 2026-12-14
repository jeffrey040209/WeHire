"""Final input policy and calendar cooldown through candidate APIs; no model calls."""
from datetime import UTC, datetime, timedelta
import pytest
from sqlalchemy import select, func
from test_auth import harness  # noqa: F401
from test_documents import setup, upload, pdf
from test_candidate_vacancies import approved, candidate
from test_eligibility_api import setup as answers_setup, body, send
from test_assessments import picture
from app.models import Application, Document
from app.db.soft_delete import soft_delete
from app.services import candidate_vacancies, application_policy, assessments


@pytest.mark.parametrize("start,expected", [
    ((2026, 8, 31), (2027, 2, 28)), ((2023, 8, 31), (2024, 2, 29)),
    ((2026, 12, 14), (2027, 6, 14)), ((2026, 3, 31), (2026, 9, 30)),
])
def test_six_calendar_months_clamps_month_end(start, expected):
    result = application_policy.reapply_at(datetime(*start, 9, 15, tzinfo=UTC))
    assert result == datetime(*expected, 9, 15, tzinfo=UTC)


def test_resume_final_and_missing_assessments_remain_open(harness, monkeypatch):
    h=harness; app,path,head=setup(h,monkeypatch)
    assert upload(h,path,head).status_code==201
    assert upload(h,path,head).json()["replayed"]
    for data in [pdf(),pdf(pages=2)]:
        assert upload(h,path,{**head,"Idempotency-Key":"replacement"},data).status_code==409
    context=next(x for x in h.client.get("/candidate/resume-contexts").json()["items"] if x["application_id"]==app.id)
    assert not context["can_submit"] and context["can_submit_assessments"]=={"disc":True,"iq":True}
    assert not h.client.get(path).json()["can_submit"]
    assert h.db.scalar(select(func.count()).select_from(Document).where(Document.application_id==app.id))==1
    document=h.db.scalar(select(Document).where(Document.application_id==app.id))
    soft_delete(h.db,document);h.db.commit()
    assert upload(h,path,{**head,"Idempotency-Key":"after-archive"}).status_code==409


def test_assessments_final_per_kind_and_idempotent(harness,monkeypatch):
    h=harness;app,_,head=setup(h,monkeypatch)
    monkeypatch.setattr(assessments,"get_settings",lambda:h.settings)
    path=f"/applications/{app.id}/assessments/iq"
    def submit(key, kind="iq"):
        return h.client.post(f"/applications/{app.id}/assessments/{kind}",headers={**head,"Idempotency-Key":key},
            data={"provider":"mensa" if kind=="iq" else "123test"},files=[("files",("result.png",picture(),"image/png"))])
    first=submit("first-iq");assert first.status_code==201,first.text
    assert submit("first-iq").json()["replayed"]
    assert submit("second-iq").status_code==409
    assert submit("first-disc","disc").status_code==201
    assert submit("second-disc","disc").status_code==409
    context=next(x for x in h.client.get("/candidate/resume-contexts").json()["items"] if x["application_id"]==app.id)
    assert context["can_submit"] and context["can_submit_assessments"]=={"disc":False,"iq":False}


def test_answers_final_but_replay_safe(harness,monkeypatch):
    h=harness;app,_,_,head,_=answers_setup(h,monkeypatch)
    assert send(h,app,head,body(h,app,[]),"missing-answers").status_code==422
    initial=body(h,app)
    assert send(h,app,head,initial).status_code==200
    assert send(h,app,head,initial).json()["replayed"]
    assert not h.client.get(f"/applications/{app}/mandatory-questions").json()["can_answer"]
    revised=body(h,app);revised["answers"][0]["answer"]="no"
    assert send(h,app,head,revised,"changed-answers").status_code==409
    assert len(h.client.get(f"/applications/{app}/mandatory-answers/history").json()["items"])==1


@pytest.mark.parametrize("archived",[False,True])
def test_reapplication_cutoff_preserves_history_and_resets_inputs(harness,monkeypatch,archived):
    h=harness;vacancy,_,_=approved(h);head=candidate(h)
    endpoint=f"/candidate/vacancies/{vacancy['id']}/apply"
    first=h.client.post(endpoint,headers=head,json={}).json()
    old=h.db.get(Application,first["application_id"])
    cutoff=application_policy.reapply_at(old.created_at)
    monkeypatch.setattr(candidate_vacancies,"now",lambda:cutoff-timedelta(microseconds=1))
    assert h.client.post(endpoint,headers=head,json={}).json()["application_id"]==old.id
    # Historical archived records count toward the same waiting period.
    if archived:
        soft_delete(h.db,old);h.db.commit()
        assert h.client.post(endpoint,headers=head,json={}).status_code==409
    monkeypatch.setattr(candidate_vacancies,"now",lambda:cutoff)
    response=h.client.post(endpoint,headers=head,json={})
    assert response.status_code==201,response.text
    new=response.json();assert new["application_id"]!=old.id
    assert (h.db.get(Application,old.id,execution_options={"include_deleted":True}).deleted_at is not None)==archived
    assert h.client.post(endpoint,headers=head,json={}).json()["application_id"]==new["application_id"]
    assert h.db.scalar(select(func.count()).select_from(Application).where(Application.vacancy_id==vacancy["id"]).execution_options(include_deleted=True))==2
    contexts=h.client.get("/candidate/resume-contexts").json()["items"]
    assert next(x for x in contexts if x["application_id"]==new["application_id"])["can_submit"]

    if not archived:
        assert not next(x for x in contexts if x["application_id"]==old.id)["can_submit"]
        assert upload(h,f"/applications/{old.id}/resumes",{**head,"Idempotency-Key":"old-attempt"}).status_code==409
