"""Ownership, admin privilege and staff assignment for legacy screenshots; new uploads are retired."""
import pytest
from test_auth import harness,ORIGIN  # noqa: F401
from test_documents import setup
from test_assessments import picture, legacy
from test_vacancies import headers
from app.services import assessments
from app.models import Administrator
from test_documents import upload
from app.models import Application
from app.models.assessment import AssessmentExtraction, AssessmentInterpretation


def test_legacy_screenshots_stay_scoped_and_readable(harness,monkeypatch):
    h=harness;app,_,head=setup(h,monkeypatch)
    monkeypatch.setattr(assessments,'get_settings',lambda:h.settings)
    legacy(h.db,app.id,h.users['bob'].id)
    listing=h.client.get(f'/applications/{app.id}/assessments').json();item=listing['items'][0]
    assert 'explanation' not in item and 'links' not in listing and 'max_images' not in listing
    image=f"/applications/{app.id}/assessments/{item['id']}/images/{item['images'][0]['id']}"
    response=h.client.get(image);assert response.content==picture() and response.headers['cache-control']=='no-store'
    h.login('carol');assert h.client.get(image).status_code==404
    assert h.client.get(f'/applications/{app.id}/assessments').status_code==404
    h.login('manager');assert h.client.get(f'/staff/applications/{app.id}/assessments').status_code==404
    h.login('hr');assert h.client.get(f'/staff/applications/{app.id}/assessments').status_code==200
    assert h.client.get(image).status_code==403


@pytest.mark.parametrize('kind,status',[('iq',410),('disc',422)])
def test_screenshot_uploads_are_retired(harness,monkeypatch,kind,status):
    h=harness;app,_,head=setup(h,monkeypatch)
    path=f'/applications/{app.id}/assessments/{kind}'
    files=[('files',('result.png',picture(),'image/png'))]
    assert h.client.post(path,data={'provider':'mensa'},files=files).status_code==403
    response=h.client.post(path,headers=head,data={'provider':'mensa'},files=files)
    assert response.status_code==status,response.text
    if status==410:assert response.json()['detail']==assessments.RETIRED
    assert h.client.get('/candidate/assessment-links').status_code==404
    assert h.client.get(f'/applications/{app.id}/assessments').json()['items']==[]
    h.login('carol');csrf=h.client.get('/auth/csrf').json()['csrf_token']
    assert h.client.post(path,headers={'Origin':ORIGIN,'X-CSRF-Token':csrf,'Idempotency-Key':'other-user'},
        data={'provider':'mensa'},files=files).status_code==(404 if kind=='iq' else 422)


def test_admin_application_filters_are_global_and_admin_media_is_privileged(harness,monkeypatch):
    h=harness;app,_,head=setup(h,monkeypatch)
    monkeypatch.setattr(assessments,'get_settings',lambda:h.settings)
    legacy(h.db,app.id,h.users['bob'].id)
    h.login('manager');assert h.client.get(f'/admin/applications/{app.id}/assessments').status_code==403
    h.db.add(Administrator(user_id=h.users['hr'].id));h.db.commit();h.login('hr')
    data=h.client.get('/admin/applications?recommendation=processing_issue&decision=not_reviewed&limit=1')
    assert data.status_code==200,data.text
    assert data.json()['total']>=1 and len(data.json()['items'])==1
    assert h.client.get('/admin/applications?decision=shortlist').json()['total']==0
    counts=h.client.get('/admin/applications?decision=shortlist').json()['decision_counts']
    assert counts['shortlist']==0 and counts['all']>=1 and counts['all']==sum(counts[k] for k in ('not_reviewed','shortlist','hold','reject'))
    assert h.client.get('/admin/applications?recommendation=not_a_category').status_code==422
    response=h.client.get(f'/admin/applications/{app.id}/assessments');assert response.status_code==200
    item=response.json()['items'][0]
    assert h.client.get(f"/admin/applications/{app.id}/assessments/{item['id']}/images/{item['images'][0]['id']}").content==picture()


def test_completion_is_per_application_and_not_ai_status(harness, monkeypatch):
    h = harness
    application, path, head = setup(h, monkeypatch)
    monkeypatch.setattr(assessments, 'get_settings', lambda: h.settings)
    endpoint = f'/applications/{application.id}/assessments'
    initial = h.client.get(endpoint).json()
    assert initial['required'] is True and 'optional' not in initial
    assert initial['completion']['missing'] == ['resume', 'disc', 'iq']
    resume = upload(h, path, head)
    assert resume.status_code == 201, resume.text
    assert resume.json()['completion']['missing'] == ['disc', 'iq']
    legacy(h.db, application.id, h.users['bob'].id)
    after = h.client.get(endpoint).json()['completion']
    assert after['missing'] == ['disc'] and after['received']['iq'] is True
    built=h.client.post(f'/applications/{application.id}/disc-questionnaire/submissions',headers={**head,'Idempotency-Key':'required-builtin-disc'},
        json={'questionnaire_id':'wehire-disc-3','answers':[{'group':n,'most_like':0,'least_like':1} for n in range(1,29)]})
    assert built.status_code==201,built.text
    listing = h.client.get(endpoint).json()
    assert listing['completion']['complete'] is True
    # No worker/model has run: received artifacts, not interpretation outcomes, establish receipt.
    assert all(item['report_status'] is None for item in listing['items'])
    assert h.client.get(path).json()['completion']['complete'] is True
    other = Application(candidate_user_id=h.users['bob'].id, vacancy_id=application.vacancy_id)
    # A different candidate's application must not borrow these uploads.
    other.candidate_user_id = h.users['carol'].id
    h.db.add(other);h.db.commit()
    h.login('carol')
    assert h.client.get(f'/applications/{other.id}/assessments').json()['completion']['missing'] == ['resume','disc','iq']
    assert h.client.get(endpoint).status_code == 404


def test_completion_exposes_latest_interpretation_failure_and_recovery(harness, monkeypatch):
    h=harness
    application, path, head=setup(h,monkeypatch)
    monkeypatch.setattr(assessments,'get_settings',lambda:h.settings)
    endpoint=f'/applications/{application.id}/assessments'
    submission_id=legacy(h.db,application.id,h.users['bob'].id).id
    job=assessments.store.jobs(h.db,submission_id)[0]
    assert h.client.get(endpoint).json()['completion']['processing']=={'disc':'not_submitted','iq':'queued'}
    job.status='failed';job.failure_code='invalid_model_output';h.db.commit()
    failed=h.client.get(endpoint).json()
    assert failed['completion']['received']['iq'] is True
    assert failed['completion']['processing']['iq']=='failed'
    assert failed['items'][0]['status']=='failed'
    assert h.client.get(path).json()['completion']['processing']['iq']=='failed'
    # A retry must replace the stale failure in the summary, without requiring a new upload.
    job.status='queued';job.failure_code=None;h.db.commit()
    assert h.client.get(endpoint).json()['completion']['processing']['iq']=='queued'
    job.status='succeeded';h.db.commit()
    assert h.client.get(endpoint).json()['completion']['processing']['iq']=='needs_review'
    report=AssessmentExtraction(job_id=job.id,submission_id=submission_id,data={'status':'partial'})
    h.db.add(report);h.db.flush()
    h.db.add(AssessmentInterpretation(job_id=job.id,extraction_id=report.id,data={'summary_sentences':['Synthetic report.','Unverified result.']}));h.db.commit()
    assert h.client.get(endpoint).json()['completion']['processing']['iq']=='needs_review'
    # A legacy result cannot be replaced: new screenshot uploads are retired.
    head['Idempotency-Key']='new-iq-status-002'
    replacement=h.client.post(endpoint+'/iq',headers=head,data={'provider':'mensa'},
        files=[('files',('new-iq.png',picture(),'image/png'))])
    assert replacement.status_code==410,replacement.text
    assert h.client.get(endpoint).json()['completion']['processing']['iq']=='needs_review'
