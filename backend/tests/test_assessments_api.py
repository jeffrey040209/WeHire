"""Ownership, admin privilege, staff assignment and multipart API checks."""
import pytest
from test_auth import harness,ORIGIN  # noqa: F401
from test_documents import setup
from test_assessments import picture
from test_vacancies import headers
from app.services import assessments
from app.models import Administrator, AssessmentLink
from test_documents import upload
from app.models import Application
from app.models.assessment import AssessmentExtraction, AssessmentInterpretation


def test_candidate_upload_and_scoped_images(harness,monkeypatch):
    h=harness;app,_,head=setup(h,monkeypatch)
    monkeypatch.setattr(assessments,'get_settings',lambda:h.settings)
    path=f'/applications/{app.id}/assessments/iq'
    files=[('files',('result.png',picture(),'image/png'))]
    assert h.client.post(path,data={'provider':'mensa'},files=files).status_code==403
    result=h.client.post(path,headers=head,data={'provider':'mensa'},files=files)
    assert result.status_code==201,result.text
    assert h.client.post(path,headers=head,data={'provider':'mensa'},files=files).json()['replayed']
    listing=h.client.get(f'/applications/{app.id}/assessments').json();item=listing['items'][0]
    assert 'explanation' not in item and listing['links']==assessments.links(h.db) and set(listing['links'])=={'iq'}
    image=f"/applications/{app.id}/assessments/{item['id']}/images/{item['images'][0]['id']}"
    response=h.client.get(image);assert response.content==picture() and response.headers['cache-control']=='no-store'
    h.login('carol');assert h.client.get(image).status_code==404
    assert h.client.get(f'/applications/{app.id}/assessments').status_code==404
    h.login('manager');assert h.client.get(f'/staff/applications/{app.id}/assessments').status_code==404
    h.login('hr');assert h.client.get(f'/staff/applications/{app.id}/assessments').status_code==200
    assert h.client.get(image).status_code==403


def test_multipart_types_limits_and_role_injection(harness,monkeypatch):
    h=harness;app,_,head=setup(h,monkeypatch)
    monkeypatch.setattr(assessments,'get_settings',lambda:h.settings)
    path=f'/applications/{app.id}/assessments/iq'
    assert h.client.post(path,headers=head,json={'provider':'mensa'}).status_code==415
    assert h.client.post(path,headers=head,data={'provider':'mensa'},files=[('files',('x.png',picture(),'image/png'))]*4).status_code==400
    assert h.client.post(path,headers=head,data={'provider':'mensa','candidate_user_id':str(h.users['carol'].id)},files=[('files',('x.png',picture(),'image/png'))]).status_code==400
    assert h.client.post(path,headers=head,data={'provider':'mensa'},files=[('files',('x.png',b'<svg/>','image/png'))]).status_code==422


def test_admin_application_filters_are_global_and_admin_media_is_privileged(harness,monkeypatch):
    h=harness;app,_,head=setup(h,monkeypatch)
    monkeypatch.setattr(assessments,'get_settings',lambda:h.settings)
    assert h.client.post(f'/applications/{app.id}/assessments/iq',headers=head,data={'provider':'mensa'},files=[('files',('iq.png',picture(),'image/png'))]).status_code==201
    h.login('manager');assert h.client.get(f'/admin/applications/{app.id}/assessments').status_code==403
    h.db.add(Administrator(user_id=h.users['hr'].id));h.db.commit();h.login('hr')
    data=h.client.get('/admin/applications?recommendation=processing_issue&decision=not_reviewed&limit=1')
    assert data.status_code==200,data.text
    assert data.json()['total']>=1 and len(data.json()['items'])==1
    assert h.client.get('/admin/applications?decision=shortlist').json()['total']==0
    assert h.client.get('/admin/applications?recommendation=not_a_category').status_code==422
    response=h.client.get(f'/admin/applications/{app.id}/assessments');assert response.status_code==200
    item=response.json()['items'][0]
    assert h.client.get(f"/admin/applications/{app.id}/assessments/{item['id']}/images/{item['images'][0]['id']}").content==picture()


def test_required_upload_completion_is_per_application_and_not_ai_status(harness, monkeypatch):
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
    for kind, provider, missing in [('iq', 'mensa', ['disc'])]:
        head['Idempotency-Key'] = f'required-{kind}-001'
        result = h.client.post(endpoint+'/'+kind, headers=head, data={'provider': provider},
            files=[('files', ('result.png', picture(), 'image/png'))])
        assert result.status_code == 201, result.text
        assert result.json()['completion']['missing'] == missing
        assert result.json()['completion']['complete'] == (not missing)
        replay = h.client.post(endpoint+'/'+kind, headers=head, data={'provider': provider},
            files=[('files', ('result.png', picture(), 'image/png'))])
        assert replay.json()['replayed'] is True
        assert replay.json()['completion'] == result.json()['completion']
    built=h.client.post(f'/applications/{application.id}/disc-questionnaire/submissions',headers={**head,'Idempotency-Key':'required-builtin-disc'},
        json={'questionnaire_id':'wehire-disc-2','answers':[{'group':n,'most_like':0,'least_like':1} for n in range(1,29)]})
    assert built.status_code==201,built.text
    listing = h.client.get(endpoint).json()
    assert listing['completion']['complete'] is True
    # No worker/model has run: uploaded artifacts, not interpretation outcomes, establish receipt.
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
    response=h.client.post(endpoint+'/iq',headers=head,data={'provider':'mensa'},
        files=[('files',('disc.png',picture(),'image/png'))])
    assert response.status_code==201,response.text
    submission_id=response.json()['submission_id']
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
    # A submitted assessment cannot be replaced, even when interpretation needs review.
    head['Idempotency-Key']='new-disc-status-002'
    replacement=h.client.post(endpoint+'/iq',headers=head,data={'provider':'mensa'},
        files=[('files',('new-disc.png',picture(),'image/png'))])
    assert replacement.status_code==409,replacement.text
    assert h.client.get(endpoint).json()['completion']['processing']['iq']=='needs_review'


@pytest.mark.parametrize('kind', ['disc', 'iq'])
def test_other_provider_is_rejected_for_new_uploads(harness, monkeypatch, kind):
    h=harness
    application, _, head=setup(h,monkeypatch)
    monkeypatch.setattr(assessments,'get_settings',lambda:h.settings)
    response=h.client.post(f'/applications/{application.id}/assessments/{kind}',
        headers=head,data={'provider':'other'},
        files=[('files',('result.png',picture(),'image/png'))])
    assert response.status_code==422,response.text
    assert h.client.get(f'/applications/{application.id}/assessments').json()['items']==[]


def test_uploads_accept_administrator_managed_test_names(harness,monkeypatch):
    h=harness;app,_,head=setup(h,monkeypatch)
    monkeypatch.setattr(assessments,'get_settings',lambda:h.settings)
    h.db.add(AssessmentLink(kind='iq',name='Mensa Norway',url='https://test.mensa.no/'));h.db.commit()
    image=[('files',('iq.png',picture(),'image/png'))]
    assert {'name':'Mensa Norway','url':'https://test.mensa.no/'} in h.client.get('/candidate/assessment-links').json()['iq']
    assert h.client.post(f'/applications/{app.id}/assessments/disc',headers=head,data={'provider':'Mensa Norway'},files=image).status_code==422
    assert h.client.post(f'/applications/{app.id}/assessments/iq',headers=head,data={'provider':'Unlisted test'},files=image).status_code==422
    result=h.client.post(f'/applications/{app.id}/assessments/iq',headers=head,data={'provider':'Mensa Norway'},files=image)
    assert result.status_code==201,result.text
    assert h.client.get(f'/applications/{app.id}/assessments').json()['items'][0]['provider']=='Mensa Norway'

