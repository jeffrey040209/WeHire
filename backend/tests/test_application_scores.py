"""Stored scores, scoped ordering and access checks; mocked provider results only."""
from datetime import datetime, timezone

from test_auth import harness  # noqa: F401
from test_matching_api import setup, enqueue
from test_matching_postgresql import response
from app.models import Administrator, Application, ApplicationScreeningContext
from app.schemas.matching import MatchingSnapshot
from app.services import jobs


def test_admin_score_display_sort_and_invalidation(harness, monkeypatch):
    h = harness
    app, doc, ext, base, head, worker = setup(h, monkeypatch)
    queued = enqueue(h, base, head, ext.id, 'score-display-test')
    assert queued.status_code == 202, queued.text
    lease = jobs.claim(h.db, worker)
    h.db.commit()
    snapshot = MatchingSnapshot.model_validate(lease.payload)
    assert jobs.complete(h.db, lease, {'output': response(snapshot), 'model_calls': 1})
    h.db.commit()
    h.db.add(Administrator(user_id=h.users['hr'].id))
    pending = Application(candidate_user_id=h.users['carol'].id, vacancy_id=app.vacancy_id)
    h.db.add(pending)
    h.db.flush()
    h.db.add(ApplicationScreeningContext(application_id=pending.id, vacancy_id=app.vacancy_id,
        configuration_id=doc['configuration_id'], bound_by=h.users['carol'].id, basis='self_application'))
    h.db.commit()
    endpoint = '/admin/applications'
    assert h.client.get(endpoint + '?score_order=desc').status_code == 422
    query = f'?configuration_id={doc["configuration_id"]}&score_order=desc'
    result = h.client.get(endpoint + query)
    assert result.status_code == 200, result.text
    data = result.json()
    assert data['total'] == 2
    assert [item['id'] for item in data['items']] == [app.id, pending.id]
    assert data['items'][0]['screening_score']['final_total'] == '75.00'
    assert data['items'][1]['screening_score'] is None
    assert any(scope['configuration_id'] == doc['configuration_id'] for scope in data['score_scopes'])
    assert h.client.get(endpoint + query + '&limit=1&offset=1').json()['items'][0]['id'] == pending.id
    assert h.client.get(endpoint + query.replace('desc', 'asc') + '&limit=1').json()['items'][0]['id'] == app.id
    assert h.client.get(endpoint + '?configuration_id=999999').json()['total'] == 0
    assert h.client.get(endpoint + '?score_order=invalid').status_code == 422
    queued = enqueue(h, base, head, ext.id, 'score-reassessment-test')
    assert queued.status_code == 202, queued.text
    data = h.client.get(endpoint + query).json()
    assert next(item for item in data['items'] if item['id'] == app.id)['screening_score'] is None
    lease = jobs.claim(h.db, worker)
    h.db.commit()
    output = response(MatchingSnapshot.model_validate(lease.payload))
    for criterion in output['criteria']:
        criterion.update(rating=0, citations=[])
    assert jobs.complete(h.db, lease, {'output': output, 'model_calls': 1})
    h.db.commit()
    assert h.client.get(endpoint + query).json()['items'][0]['screening_score']['final_total'] == '0.00'
    for who in ['bob', 'manager']:
        h.login(who)
        assert h.client.get(endpoint + query).status_code == 403


def test_admin_sorts_by_applied_timestamp_before_pagination(harness):
    h = harness
    h.db.add(Administrator(user_id=h.users['hr'].id))
    bob = h.applications['bob']
    carol = h.applications['carol']
    latest = h.applications['carol_same_vacancy']
    bob.created_at = datetime(2025, 12, 17, 3, 45, tzinfo=timezone.utc)
    carol.created_at = datetime(2025, 12, 17, 3, 30, tzinfo=timezone.utc)
    latest.created_at = datetime(2025, 12, 17, 4, 0, tzinfo=timezone.utc)
    h.db.commit()
    h.login('hr')

    endpoint = '/admin/applications'
    oldest = h.client.get(endpoint + '?applied_order=asc&limit=1')
    assert oldest.status_code == 200, oldest.text
    assert oldest.json()['items'][0]['id'] == carol.id
    newest = h.client.get(endpoint + '?applied_order=desc')
    assert newest.status_code == 200, newest.text
    assert [item['id'] for item in newest.json()['items']] == [latest.id, bob.id, carol.id]
