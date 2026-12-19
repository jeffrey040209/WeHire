"""Scoped discovery for staff resume review; no LLM calls or new permissions."""
import pytest
from test_auth import harness  # noqa: F401
from app.db.soft_delete import soft_delete
from app.models import VacancyAssignment
from sqlalchemy import select


def test_application_listing_requires_staff_and_assignment(harness):
    h=harness;path=f"/staff/vacancies/{h.vacancies[0].id}/applications"
    assert h.client.get(path).status_code==401
    h.login("bob");assert h.client.get(path).status_code==403
    h.login("manager");assert h.client.get(path).status_code==404
    h.login("hr")
    response=h.client.get(path+"?limit=1&offset=0")
    assert response.status_code==200,response.text
    data=response.json()
    assert data["total"]==2 and len(data["items"])==1
    assert data["vacancy"]["id"]==h.vacancies[0].id
    assert set(data["items"][0])=={"application_id","candidate_email","candidate_name","candidate_phone","created_at","is_external"}
    second=h.client.get(path+"?limit=1&offset=1").json()
    assert second["items"][0]["application_id"]!=data["items"][0]["application_id"]
    assert h.client.get(f"/staff/vacancies/{h.vacancies[1].id}/applications").status_code==404
    assert response.headers["cache-control"]=="no-store"


def test_listing_excludes_archived_applications_and_revoked_assignment(harness):
    h=harness;vacancy=h.vacancies[0]
    h.login("hr")
    path=f"/staff/vacancies/{vacancy.id}/applications"
    soft_delete(h.db,h.applications["bob"]);h.db.commit()
    assert h.client.get(path).json()["total"]==1
    assignment=h.db.scalar(select(VacancyAssignment).where(VacancyAssignment.vacancy_id==vacancy.id))
    soft_delete(h.db,assignment);h.db.commit()
    assert h.client.get(path).status_code==404


@pytest.mark.parametrize("query",["limit=0","limit=101","offset=-1"])
def test_listing_bounds(harness,query):
    h=harness;h.login("hr")
    assert h.client.get(f"/staff/vacancies/{h.vacancies[0].id}/applications?{query}").status_code==422
