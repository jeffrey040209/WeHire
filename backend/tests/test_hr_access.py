"""Role-based vacancy access: HR sees every vacancy, a hiring manager only the vacancies they created."""
from sqlalchemy import select

from test_admin import administrator  # noqa: F401 -- fixture
from test_auth import harness  # noqa: F401
from test_vacancies import BASE, brief, headers
from app.models import User, Vacancy, VacancyAssignment
from app.services.identity import add_role


def assigned(h, user_id):
    return set(h.db.scalars(select(VacancyAssignment.vacancy_id).where(VacancyAssignment.user_id == user_id)))


def new_manager(h, name):
    user = User(email=f"{name}@example.com", password_hash=h.users["manager"].password_hash)
    h.db.add(user); h.db.flush(); add_role(h.db, user, "hiring_manager"); h.db.commit()
    return user


def test_new_vacancy_records_creator_and_reaches_every_hr(harness):
    h = harness
    other = new_manager(h, "other.manager")
    vacancy = h.client.post(BASE, headers=headers(h, "manager"), json=brief()).json()
    h.db.expire_all()
    assert h.db.get(Vacancy, vacancy["id"]).created_by_id == h.users["manager"].id
    assert vacancy["id"] in assigned(h, h.users["manager"].id)
    assert vacancy["id"] in assigned(h, h.users["hr"].id)
    assert vacancy["id"] not in assigned(h, other.id)
    # The other hiring manager cannot open it; the creator and HR can.
    assert h.client.get(f"{BASE}/{vacancy['id']}").status_code == 200
    headers(h, "other.manager"); assert h.client.get(f"{BASE}/{vacancy['id']}").status_code == 404
    headers(h, "hr"); assert h.client.get(f"{BASE}/{vacancy['id']}").status_code == 200


def test_granting_and_revoking_hr_follows_created_vacancies(administrator):
    h = administrator
    manager = h.users["manager"]
    own = h.client.post(BASE, headers=headers(h, "manager"), json=brief()).json()["id"]
    headers(h, "hr")
    csrf = {**h.headers, "X-CSRF-Token": h.client.get("/auth/csrf").json()["csrf_token"]}
    every = set(h.db.scalars(select(Vacancy.id)))
    assert h.client.post(f"/admin/users/{manager.id}/roles", headers=csrf, json={"role": "hr"}).status_code == 200
    h.db.expire_all()
    assert assigned(h, manager.id) == every
    assert h.client.delete(f"/admin/users/{manager.id}/roles/hr", headers=csrf).status_code == 200
    h.db.expire_all()
    assert assigned(h, manager.id) == {own}
    # Granting HR again restores the removed assignments instead of duplicating them.
    assert h.client.post(f"/admin/users/{manager.id}/roles", headers=csrf, json={"role": "hr"}).status_code == 200
    h.db.expire_all()
    assert assigned(h, manager.id) == every
    rows = h.db.scalars(select(VacancyAssignment).where(VacancyAssignment.user_id == manager.id).execution_options(include_deleted=True))
    assert len(list(rows)) == len(every)


def test_staff_access_lists_only_own_vacancies_for_hiring_managers(harness):
    h = harness
    mine = h.client.post(BASE, headers=headers(h, "manager"), json=brief()).json()["id"]
    listed = {v["id"] for v in h.client.get("/staff/access").json()["vacancies"]}
    assert listed == {mine}
