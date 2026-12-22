"""Approved-only discovery and session-bound self-application on SQLite and PostgreSQL."""
from sqlalchemy import func,select
import pytest
from test_auth import harness,ORIGIN  # noqa: F401
from test_vacancies import created,approve,brief,BASE,publish_questions
from test_documents import upload,text_pdf
from app.models import Application,Document,DocumentContent
from app.db.soft_delete import soft_delete
from app.services import documents
from app.api.routes import documents as route
from test_vacancies import headers

SAFE={'id','intake_closed','title','jd','responsibilities','seniority','location','employment_type','work_mode','min_cgpa','min_experience_years',
      'salary_min','salary_max','salary_currency','salary_period','levels'}

def approved(h):
    vacancy,version,head=created(h,with_scorecard=True)
    assert approve(h,vacancy,version,head).status_code==200
    publish_questions(h.db,vacancy['id'],version['id'],h.users['hr'].id)
    return vacancy,version,head

def candidate(h,who='bob'):
    assert h.login(who).status_code==200
    return {'Origin':ORIGIN,'X-CSRF-Token':h.client.get('/auth/csrf').json()['csrf_token']}

def test_only_approved_candidate_safe_snapshots_and_search(harness):
    h=harness
    vacancy,version,head=approved(h)
    draft=h.client.post(f"{BASE}/{vacancy['id']}/drafts",headers=head,json={}).json()['versions'][0]
    # A newer private draft MUST NOT replace the approved candidate-facing brief.
    body={**brief(),'title':'PRIVATE DRAFT','jd':'Confidential draft information','revision':draft['revision']}
    assert h.client.put(f"{BASE}/{vacancy['id']}/versions/{draft['id']}",headers=head,json=body).status_code==200
    unpublished,_,_=created(h,payload={**brief(),'title':'Never approved'})
    candidate(h)
    response=h.client.get('/candidate/vacancies')
    assert response.status_code==200 and response.headers['cache-control']=='no-store'
    items=response.json()['items'];assert len(items)==1 and items[0]['id']==vacancy['id']
    assert set(items[0])==SAFE and items[0]['title']==brief()['title']
    assert 'PRIVATE' not in response.text and 'mandatory_rules' not in response.text and 'criteria' not in response.text
    assert h.client.get('/candidate/vacancies?q=cheras').json()['total']==1
    assert h.client.get('/candidate/vacancies?q=never').json()['total']==0
    assert h.client.get('/candidate/vacancies?q=%25').json()['total']==0
    assert h.client.get('/candidate/vacancies?limit=1&offset=1').json()['items']==[]
    assert h.client.get(f"/candidate/vacancies/{unpublished['id']}").status_code==404
    assert set(h.client.get(f"/candidate/vacancies/{vacancy['id']}").json())==SAFE


def test_self_apply_upload_reuse_and_candidate_isolation(harness,monkeypatch):
    h=harness;vacancy,_,_=approved(h);head=candidate(h)
    before=h.db.scalar(select(func.count()).select_from(Application))
    endpoint=f"/candidate/vacancies/{vacancy['id']}/apply"
    applied=h.client.post(endpoint,headers=head,json={})
    assert applied.status_code==201,applied.text
    data=applied.json();identifier=data['application_id']
    assert data['vacancy_id']==vacancy['id'] and data['resume_url']==f'/candidate/resume?application_id={identifier}'
    assert h.db.get(Application,identifier).candidate_user_id==h.users['bob'].id
    repeated=h.client.post(endpoint,headers=head)
    assert repeated.status_code==200 and repeated.json()['application_id']==identifier and not repeated.json()['created']
    assert h.db.scalar(select(func.count()).select_from(Application))==before+1
    # Existing upload and text-preview paths work immediately; no HR/admin linking call.
    monkeypatch.setattr(documents,'get_settings',lambda:h.settings);monkeypatch.setattr(route,'get_settings',lambda:h.settings)
    path=f'/applications/{identifier}/resumes'
    result=upload(h,path,{**head,'Idempotency-Key':'self-applied-resume'},text_pdf())
    assert result.status_code==201,result.text
    doc=result.json()['document']
    assert h.client.get(path+f"/{doc['id']}/download").content==text_pdf()
    assert 'Python' in h.client.get(path+f"/{doc['id']}/text").json()['extracted_text']
    head=candidate(h,'carol')
    assert h.client.get(path).status_code==404
    second=h.client.post(endpoint,headers=head,json={})
    assert second.status_code==201 and second.json()['application_id']!=identifier
    assert h.db.get(Application,second.json()['application_id']).candidate_user_id==h.users['carol'].id

@pytest.mark.parametrize('payload',[{'candidate_user_id':1},{'user_id':1},{'roles':['hr']},{'is_admin':True},{'vacancy_id':999},{'application_id':1},{'ownership':{}}])
def test_owner_role_and_target_injection_rejected(harness,payload):
    h=harness;vacancy,_,_=approved(h);head=candidate(h)
    count=h.db.scalar(select(func.count()).select_from(Application))
    assert h.client.post(f"/candidate/vacancies/{vacancy['id']}/apply",headers=head,json=payload).status_code==422
    assert h.db.scalar(select(func.count()).select_from(Application))==count


def test_auth_csrf_archived_app_and_closed_vacancy(harness):
    h=harness;vacancy,version,staff_head=approved(h)
    endpoint=f"/candidate/vacancies/{vacancy['id']}/apply"
    assert h.client.get('/candidate/vacancies').status_code==403
    head=candidate(h)
    assert h.client.post(endpoint,json={}).status_code==403
    assert h.client.post(endpoint,headers={**head,'Origin':'https://untrusted.example'},json={}).status_code==403
    first=h.client.post(endpoint,headers=head,json={}).json()
    soft_delete(h.db,h.db.get(Application,first['application_id']));h.db.commit()
    assert h.client.post(endpoint,headers=head,json={}).status_code==409
    assert h.db.scalar(select(Application).where(Application.id==first['application_id'])) is None
    staff_head=headers(h)
    assert h.client.post(f"{BASE}/{vacancy['id']}/archive",headers=staff_head).status_code==200
    head=candidate(h,'carol')
    assert h.client.get('/candidate/vacancies').json()['total']==0
    assert h.client.get(f"/candidate/vacancies/{vacancy['id']}").status_code==404
    assert h.client.post(endpoint,headers=head,json={}).status_code==404
    assert h.client.post('/candidate/vacancies/999999/apply',headers=head,json={}).status_code==404
    h.client.cookies.clear()
    assert h.client.get('/candidate/vacancies').status_code==401
    assert h.client.post(endpoint,headers=head,json={}).status_code==401


def test_preserves_legacy_application_and_removed_admin_creation(harness):
    h=harness;vacancy,_,_=approved(h)
    existing=Application(candidate_user_id=h.users['bob'].id,vacancy_id=vacancy['id'])
    h.db.add(existing);h.db.commit();head=candidate(h)
    applied=h.client.post(f"/candidate/vacancies/{vacancy['id']}/apply",headers=head,json={})
    assert applied.status_code==200 and applied.json()['application_id']==existing.id
    assert h.client.post('/admin/applications',headers=head,json={'candidate_user_id':h.users['bob'].id,'vacancy_id':vacancy['id']}).status_code==405


def test_close_intake_keeps_existing_internal_application_usable(harness, monkeypatch):
    h = harness
    vacancy, version, _ = approved(h)
    url = f"/candidate/vacancies/{vacancy['id']}"
    intake = f"{BASE}/{vacancy['id']}/intake"
    applied = h.client.post(url + "/apply", headers=candidate(h))
    assert applied.status_code == 201
    application_id = applied.json()["application_id"]
    assert h.client.put(intake, headers=candidate(h), json={"closed": True}).status_code == 403
    assert h.client.put(intake, headers=headers(h, "manager"), json={"closed": True}).status_code == 404

    staff = headers(h)
    assert h.client.put(intake, json={"closed": True}).status_code == 403
    closed = h.client.put(intake, headers=staff, json={"closed": True})
    assert closed.status_code == 200, closed.text
    record = closed.json()
    assert record["status"] == "approved" and record["approved_version_id"] == version["id"]
    assert record["intake_closed_at"]
    repeated = h.client.put(intake, headers=staff, json={"closed": True})
    assert repeated.json()["intake_closed_at"] == record["intake_closed_at"]

    incoming = candidate(h, "carol")
    assert h.client.get("/candidate/vacancies").json()["total"] == 0
    assert h.client.get(url).json()["intake_closed"] is True
    assert h.client.post(url + "/apply", headers=incoming).status_code == 404

    existing = candidate(h)
    monkeypatch.setattr(documents, "get_settings", lambda: h.settings)
    monkeypatch.setattr(route, "get_settings", lambda: h.settings)
    uploaded = upload(h, f"/applications/{application_id}/resumes",
                      {**existing, "Idempotency-Key": "closed-intake-upload"}, text_pdf())
    assert uploaded.status_code == 201, uploaded.text
    assert h.db.get(Application, application_id).deleted_at is None

    reopened = h.client.put(intake, headers=headers(h), json={"closed": False})
    assert reopened.status_code == 200 and reopened.json()["intake_closed_at"] is None
    incoming = candidate(h, "carol")
    assert h.client.get("/candidate/vacancies").json()["total"] == 1
    assert h.client.get(url).json()["intake_closed"] is False
    assert h.client.post(url + "/apply", headers=incoming).status_code == 201
