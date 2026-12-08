from decimal import Decimal
from pydantic import SecretStr
from test_auth import harness, ORIGIN  # noqa: F401
from test_vacancies import created, headers
from app.services import salary


def test_salary_api_idempotency_scope_csrf_and_configuration(harness,monkeypatch):
    h=harness;vacancy,version,head=created(h)
    h.settings.dashscope_api_key=SecretStr('synthetic');h.settings.tavily_api_key=SecretStr('synthetic')
    monkeypatch.setattr(salary,'get_settings',lambda:h.settings)
    base=f"/staff/vacancies/{vacancy['id']}/versions/{version['id']}/salary-research/jobs"
    payload={'revision':version['revision'],'experience_min':0,'experience_max':2,'public_search_confirmed':True}
    req={**head,'Idempotency-Key':'salary-api-001'}
    assert h.client.post(base,headers={'Origin':ORIGIN},json=payload).status_code==403
    assert h.client.post(base,headers=req,json={**payload,'candidate_user_id':99}).status_code==422
    # Comparison limits are loaded from the saved role, never supplied by the browser.
    from app.crud import vacancies as vacancy_store, jobs as job_store
    config=vacancy_store.configuration(h.db,vacancy['id'],version['id'])
    config.salary_min=4600;config.salary_max=6400;config.salary_currency='MYR';config.salary_period='month'
    h.db.commit()
    assert h.client.post(base,headers=req,json={**payload,'internal_min':1,'internal_max':2}).status_code==422
    result=h.client.post(base,headers=req,json=payload)
    assert result.status_code==202,result.text
    identifier=result.json()['id']
    saved=job_store.get(h.db,identifier).payload
    assert Decimal(saved['internal_min'])==4600 and Decimal(saved['internal_max'])==6400
    assert saved['comparison_basis']=='saved_role_salary'
    assert h.client.post(base,headers=req,json=payload).json()['id']==identifier
    assert h.client.post(base,headers=req,json={**payload,'experience_max':3}).status_code==409
    assert h.client.get(base+f'/{identifier}').status_code==200
    headers(h,'manager')
    assert h.client.get(base).status_code==404
    headers(h,'bob')
    assert h.client.get(base).status_code==403
