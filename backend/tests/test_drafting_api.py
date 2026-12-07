from pydantic import SecretStr
from test_auth import harness, ORIGIN  # noqa: F401
from test_vacancies import created, headers
from app.services import drafting, vacancies


def test_enqueue_status_permissions_and_csrf(harness,monkeypatch):
    h=harness;vacancy,version,head=created(h)
    h.settings.dashscope_api_key=SecretStr('synthetic-key')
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
