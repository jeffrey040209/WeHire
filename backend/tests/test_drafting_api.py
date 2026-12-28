from pydantic import SecretStr
from test_auth import harness, ORIGIN  # noqa: F401
from test_vacancies import created, headers
from test_drafting import proposal
from app.crud import jobs as job_store
from app.models.workflow import ProcessingJob
from app.services import drafting, scorecards, vacancies


def test_enqueue_status_permissions_and_csrf(harness,monkeypatch):
    h=harness;vacancy,version,head=created(h)
    h.settings.llm_api_key=SecretStr('synthetic-key')
    monkeypatch.setattr(drafting,'get_settings',lambda:h.settings)
    base=f"/staff/vacancies/{vacancy['id']}/versions/{version['id']}/drafting"
    data={'revision':version['revision'],'short_brief':'Hire a junior AI engineer.'}
    req={**head,'Idempotency-Key':'draft-api-request-001'}
    assert h.client.post(base+'/vacancy/jobs',headers={'Origin':ORIGIN,'Idempotency-Key':'draft-api-request-001'},json=data).status_code==403
    response=h.client.post(base+'/vacancy/jobs',headers=req,json=data)
    assert response.status_code==202,response.text
    identifier=response.json()['id']
    assert h.client.post(base+'/vacancy/jobs',headers=req,json=data).json()['id']==identifier
    assert h.client.post(base+'/vacancy/jobs',headers=req,json={**data,'short_brief':'Different'}).status_code==409
    assert h.client.get(base+f'/vacancy/jobs/{identifier}').status_code==200
    assert h.client.post(base+'/interview/jobs',headers=req,json=data).status_code==409
    assert h.client.post(base+'/vacancy/jobs',headers=req,json={**data,'role':'admin'}).status_code==422
    headers(h,'manager')
    assert h.client.get(base+'/vacancy/jobs').status_code==404
    headers(h,'bob')
    assert h.client.get(base+'/vacancy/jobs').status_code==403


def test_saving_an_update_draft_regenerates_the_scorecard(harness, monkeypatch):
    """Update description and scorecard: saving the description starts the scorecard; a failed start keeps the save."""
    h = harness; vacancy, version, head = created(h)
    h.settings.llm_api_key = SecretStr('synthetic-key')
    monkeypatch.setattr(drafting, 'get_settings', lambda: h.settings)
    monkeypatch.setattr(scorecards, 'get_settings', lambda: h.settings)
    base = f"/staff/vacancies/{vacancy['id']}/versions/{version['id']}/drafting"

    def draft(key, **extra):
        data = {'revision': current()['revision'], 'short_brief': 'Hire a junior AI engineer.', **extra}
        sent = h.client.post(base + '/vacancy/jobs', headers={**head, 'Idempotency-Key': key}, json=data)
        assert sent.status_code == 202, sent.text
        job = h.db.get(ProcessingJob, sent.json()['id'])
        job.status = 'succeeded'; job_store.add_result(h.db, job.id, {'kind': 'vacancy', 'configuration_id': version['id'],
            'source_revision': job.payload['source_revision'], 'provider': 'alibaba', 'model': 'm', 'proposal': proposal(), 'model_calls': 1}); h.db.commit()
        return sent.json()['id']

    def current():
        return h.client.get(f"/staff/vacancies/{vacancy['id']}").json()['versions'][0]

    def save(job_id):
        return h.client.post(base + f'/vacancy/jobs/{job_id}/apply', headers=head,
                             json={'revision': current()['revision'], 'review_confirmed': True})

    # Interview drafts can't ask for it; an ordinary description draft doesn't start the scorecard.
    assert h.client.post(base + '/interview/jobs', headers={**head, 'Idempotency-Key': 'draft-update-int-01'},
        json={'revision': version['revision'], 'then_scorecard': True}).status_code in (409, 422)
    plain = draft('draft-update-plain-01')
    saved = save(plain)
    assert saved.status_code == 200, saved.text
    assert 'scorecard_follow_up' not in saved.json() and not scorecards.store.active(h.db, vacancy['id'], version['id'])

    # The update draft says so, and a revision of it keeps the flag.
    flagged = draft('draft-update-flag-01', then_scorecard=True)
    assert h.client.get(base + f'/vacancy/jobs/{flagged}').json()['inputs']['then_scorecard'] is True
    revised = h.client.post(base + '/vacancy/jobs', headers={**head, 'Idempotency-Key': 'draft-update-rev-001'},
        json={'revision': current()['revision'], 'short_brief': 'Hire a junior AI engineer.', 'parent_job_id': flagged, 'instruction': 'Shorter.'})
    assert h.db.get(ProcessingJob, revised.json()['id']).payload['then_scorecard'] is True

    saved = save(flagged)
    assert saved.status_code == 200, saved.text
    follow = saved.json()['scorecard_follow_up']
    assert follow['status'] == 'started'
    job = h.db.get(ProcessingJob, follow['job_id'])
    assert job.task_type == 'scorecard.generate' and job.status == 'queued'
    assert job.payload['source_revision'] == current()['revision']

    # The model is not configured: the description is still saved, and staff are told to regenerate themselves.
    h.db.delete(job); h.db.commit()
    flagged = draft('draft-update-flag-02', then_scorecard=True)
    h.settings.llm_api_key = None
    before = current()['revision']
    saved = save(flagged)
    assert saved.status_code == 200, saved.text
    assert saved.json()['scorecard_follow_up']['status'] == 'failed' and current()['revision'] == before + 1
