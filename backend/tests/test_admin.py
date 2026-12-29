from datetime import UTC, datetime
import csv
from io import BytesIO, StringIO
import re
from xml.etree import ElementTree
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select

from test_auth import harness, ORIGIN, PASSWORD  # noqa: F401 -- reuse both DB backends
from app.api.routes import setup as setup_routes
from app.core.datetime_display import display_datetime
from app.core.security import now, verify_password
from app.db.soft_delete import soft_delete
from app.main import app
from app.models import Administrator, AdminSetup, Application, User, UserRole, VacancyAssignment, ProcessingJob
from app.crud import application_overview
from app.models.drafting import InterviewQuestionSet
from app.services import setup as setup_service, vacancies as vacancy_service
from scripts.seed_admin import seed

SETUP_TOKEN = "synthetic-private-bootstrap-key-for-tests-only"


def prepare_state(h, monkeypatch):
    state = h.db.scalar(select(AdminSetup).where(AdminSetup.id == 1).execution_options(include_deleted=True))
    if state is None:
        state = AdminSetup(id=1)
        h.db.add(state)
    h.settings.bootstrap_token = SecretStr(SETUP_TOKEN)
    monkeypatch.setattr(setup_routes, "get_settings", lambda: h.settings)
    h.db.commit()
    return state


@pytest.fixture
def administrator(harness, monkeypatch):
    h = harness
    state = prepare_state(h, monkeypatch)
    state.completed_at = now()
    h.db.add(Administrator(user_id=h.users["hr"].id))
    h.db.commit()
    assert h.login().status_code == 200
    csrf = h.client.get("/auth/csrf").json()["csrf_token"]
    h.headers = {"Origin": ORIGIN, "X-CSRF-Token": csrf}
    return h


def test_only_hr_gains_admin_access(harness):
    h = harness
    assert h.client.get("/admin/users").status_code == 401
    h.login(who="hr")
    assert h.client.get("/auth/me").json()["is_admin"] is True
    assert h.client.get("/admin/users").status_code == 200
    for name in ["manager", "bob"]:
        h.login(who=name)
        assert h.client.get("/auth/me").json()["is_admin"] is False
        assert h.client.get("/admin/users").status_code == 403
        csrf = h.client.get("/auth/csrf").json()["csrf_token"]
        assert h.client.post("/admin/users", headers={"Origin": ORIGIN, "X-CSRF-Token": csrf}, json={"email":"attack@example.com","password":PASSWORD,"role":"hr","is_admin":True}).status_code == 403


def test_export_application_downloads_one_record_for_administrators(administrator, monkeypatch):
    h = administrator
    application_id = h.applications["bob"].id
    path = f"/admin/applications/{application_id}/export"
    explanation = (
        "The candidate used SQL to reconcile records from two sources, check for duplicates, "
        "and build a repeatable sales report that the team could review every week."
    )
    quote = (
        'Built reports, including "sales", to help the team reconcile transactions '
        "from multiple systems and identify duplicate payments before the weekly review."
    )
    monkeypatch.setattr(application_overview, "score_for_application", lambda db, identifier: {
        "final_total": "75.00",
        "status": "complete",
        "criteria": [
            {"name": "SQL", "rating": 3, "weight": "30.00", "points": "22.50", "explanation": explanation, "citations": [{"quote": quote}]},
            {"name": "Spreadsheets", "rating": 3, "weight": "40.00", "points": "30.00", "citations": [{"quote": "=SUM(B2:B10)"}]},
            {"name": "Testing", "state": "assessed", "rating": 0, "weight": "15.00", "points": "0.00", "explanation": "No evidence found."},
            {"name": "Documentation", "state": "unknown", "rating": None, "weight": "15.00", "points": None, "explanation": "Assessment unavailable."},
        ],
    } if identifier == application_id else None)

    response = h.client.get(path)
    assert response.status_code == 200
    assert response.headers["content-disposition"] == f'attachment; filename="application-{application_id}.csv"'
    assert response.headers["cache-control"] == "no-store"
    rows = list(csv.reader(StringIO(response.content.decode("utf-8-sig"))))
    assert rows[0] == ["WEHIRE APPLICATION REPORT", ""]
    assessment_start = rows.index(["ASSESSMENT DETAILS", ""]) + 1
    fields = dict(row for row in rows[:assessment_start - 1] if len(row) == 2)
    assert fields["Application ID"] == str(application_id)
    assert fields["Candidate"] == "Bob Example" and fields["Email"] == h.users["bob"].email
    assert fields["Contact number"] == "'+60 12-000 0000"  # formula-injection guard on a leading +
    assert fields["Source"] == "Candidate portal"
    assert fields["Screening score"] == "75.00 / 100"
    assert fields["HR decision"] == "Not reviewed"
    evidence_start = rows.index(["KEY RESUME EVIDENCE", ""]) + 1
    assert rows[assessment_start:evidence_start - 2] == [
        ["Criterion", "Rating", "Weighted score", "Assessment explanation"],
        ["SQL", "3 of 4", "22.50 of 30.00", explanation],
        ["Spreadsheets", "3 of 4", "30.00 of 40.00", ""],
        ["Testing", "0 of 4", "0.00 of 15.00", "No evidence found."],
        ["Documentation", "Not assessed", "—", "Assessment unavailable."],
    ]
    assert rows[evidence_start:-1] == [["SQL", quote]]
    assert rows[-1] == ["Spreadsheets", "'=SUM(B2:B10)"]

    workbook = h.client.get(path, params={"format": "xlsx"})
    assert workbook.status_code == 200
    assert workbook.headers["content-disposition"] == f'attachment; filename="application-{application_id}.xlsx"'
    assert workbook.headers["cache-control"] == "no-store"
    namespace = {"x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with ZipFile(BytesIO(workbook.content)) as file:
        sheet = ElementTree.fromstring(file.read("xl/worksheets/sheet1.xml"))
        styles = ElementTree.fromstring(file.read("xl/styles.xml"))
        strings = ElementTree.fromstring(file.read("xl/sharedStrings.xml"))
    texts = [item.findtext("x:t", namespaces=namespace) for item in strings]
    workbook_rows = {
        tuple(texts[int(cell.findtext("x:v", namespaces=namespace))] for cell in row if cell.get("t") == "s"):
        row for row in sheet.findall(".//x:row", namespace)
    }
    assessment = workbook_rows[("SQL", "3 of 4", "22.50 of 30.00", explanation)]
    assert ("Testing", "0 of 4", "0.00 of 15.00", "No evidence found.") in workbook_rows
    assert ("Documentation", "Not assessed", "—", "Assessment unavailable.") in workbook_rows
    assert ("SQL", quote) in workbook_rows
    assert ("Spreadsheets", "=SUM(B2:B10)") in workbook_rows
    assert sheet.find(".//x:f", namespace) is None
    value_style = int(assessment[3].attrib["s"])
    cell_format = styles.findall("x:cellXfs/x:xf", namespace)[value_style]
    assert cell_format.find("x:alignment", namespace).attrib["wrapText"] == "1"
    assert float(assessment.attrib["ht"]) > 24

    soft_delete(h.db, h.applications["bob"])
    h.db.commit()
    assert h.client.get(path).status_code == 404
    h.login(who="manager")
    assert h.client.get(path).status_code == 403


def test_admin_user_creation_and_password_redaction(administrator):
    h = administrator
    response = h.client.post("/admin/users", headers=h.headers, json={"email":"New.Staff@example.com","password":PASSWORD,"role":"hiring_manager"})
    assert response.status_code == 201
    user = response.json()
    assert user["email"] == "new.staff@example.com" and not user["is_admin"]
    assert user["roles"] == ["hiring_manager"]
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", user["created_at"])
    assert "password" not in user and "password_hash" not in user
    assert PASSWORD not in response.text
    stored = h.db.get(User, user["id"])
    assert verify_password(stored.password_hash, PASSWORD)
    assert h.client.post("/admin/users", headers=h.headers, json={"email":user["email"],"password":PASSWORD,"role":"hr"}).status_code == 409
    bad = h.client.post("/admin/users", headers=h.headers, json={"email":"bad@example.com","password":{"secret":PASSWORD},"role":"hr"})
    assert bad.status_code == 422 and PASSWORD not in bad.text


def test_mutations_require_csrf_and_trusted_origin(administrator):
    h = administrator
    body = {"title":"Secure vacancy"}
    assert h.client.post("/admin/vacancies", headers={"Origin":ORIGIN}, json=body).status_code == 403
    assert h.client.post("/admin/vacancies", headers={**h.headers,"Origin":"https://attacker.invalid"}, json=body).status_code == 403
    assert h.client.post("/admin/vacancies", headers=h.headers, json=body).status_code == 201


def test_last_hr_cannot_be_removed_or_locked_out(administrator):
    h = administrator
    identifier = h.users["hr"].id
    assert h.client.patch(f"/admin/users/{identifier}/status", headers=h.headers, json={"enabled":False}).status_code == 409
    # The separate administrator switch is gone: HR is the highest access level.
    assert h.client.put(f"/admin/users/{identifier}/administrator", headers=h.headers, json={"enabled":False}).status_code in {404, 405}
    assert h.client.delete(f"/admin/users/{identifier}", headers=h.headers).status_code == 409
    assert h.client.delete(f"/admin/users/{identifier}/roles/hr", headers=h.headers).status_code == 409
    assert h.client.get("/auth/me").json()["is_admin"] is True


def test_hr_role_grants_administration_and_candidate_boundary_is_preserved(administrator):
    h = administrator
    candidate_id = h.users["bob"].id
    manager_id = h.users["manager"].id
    assert h.client.post(f"/admin/users/{candidate_id}/roles", headers=h.headers, json={"role":"hr"}).status_code == 409
    assert h.client.post(f"/admin/users/{manager_id}/roles", headers=h.headers, json={"role":"hr"}).json()["is_admin"] is True
    # Another active HR remains, so either can be disabled; the last one cannot lose HR.
    assert h.client.patch(f"/admin/users/{manager_id}/status", headers=h.headers, json={"enabled":False}).status_code == 200
    assert h.client.delete(f"/admin/users/{h.users['hr'].id}/roles/hr", headers=h.headers).status_code == 409


def test_password_change_and_disable_revoke_existing_sessions(administrator):
    h = administrator
    candidate_id = h.users["bob"].id
    other = TestClient(app)
    try:
        assert other.post("/auth/login", headers={"Origin":ORIGIN}, json={"email":"bob@example.com","password":PASSWORD}).status_code == 200
        assert h.client.put(f"/admin/users/{candidate_id}/password", headers=h.headers, json={"password":"replacement-test-password-only"}).status_code == 204
        assert other.get("/auth/me").status_code == 401
        assert other.post("/auth/login", headers={"Origin":ORIGIN}, json={"email":"bob@example.com","password":"replacement-test-password-only"}).status_code == 200
        assert h.client.patch(f"/admin/users/{candidate_id}/status", headers=h.headers, json={"enabled":False}).status_code == 200
        assert other.get("/auth/me").status_code == 401
    finally:
        other.close()


def test_metadata_crud_and_soft_deletion(administrator):
    h = administrator
    archived_before = h.client.get("/admin/vacancies?include_archived=true").json()["total"] - h.client.get("/admin/vacancies").json()["total"]
    vacancy = h.client.post("/admin/vacancies", headers=h.headers, json={"title":"Admin-created vacancy"}).json()
    identifier = vacancy["id"]
    assert h.client.patch(f"/admin/vacancies/{identifier}", headers=h.headers, json={"title":"Updated vacancy"}).status_code == 200
    # Access follows roles now, so vacancies cannot be assigned by hand.
    assert h.client.post("/admin/assignments", headers=h.headers, json={"user_id":h.users["manager"].id,"vacancy_id":identifier}).status_code == 405
    # Retain pre-existing ownership records; administrators no longer create applications.
    assert h.client.post("/admin/applications", headers=h.headers, json={"candidate_user_id":h.users["bob"].id,"vacancy_id":identifier}).status_code == 405
    retained = Application(candidate_user_id=h.users["bob"].id,vacancy_id=identifier)
    h.db.add(retained);h.db.commit()
    application = {"id":retained.id}
    assert isinstance(application["id"],int)
    assert h.client.delete(f"/admin/vacancies/{identifier}", headers=h.headers).status_code == 204
    assert h.db.scalar(select(Application).where(Application.id==application["id"])) is None
    assert h.db.scalar(select(Application).where(Application.id==application["id"]).execution_options(include_deleted=True)) is not None
    active = h.client.get("/admin/vacancies").json()
    archived = h.client.get("/admin/vacancies?include_archived=true").json()
    assert identifier not in [item["id"] for item in active["items"]]
    assert identifier in [item["id"] for item in archived["items"]]
    assert archived["total"] == active["total"] + archived_before + 1


def test_user_deletion_retains_rows_and_reserved_email(administrator):
    h = administrator
    total_before = h.client.get("/admin/users?include_archived=true").json()["total"]
    identifier = h.users["bob"].id
    assert h.client.delete(f"/admin/users/{identifier}", headers=h.headers).status_code == 204
    assert h.db.scalar(select(User).where(User.id==identifier)) is None
    assert h.db.scalar(select(User).where(User.id==identifier).execution_options(include_deleted=True)).deleted_at is not None
    assert h.client.post("/admin/users", headers=h.headers, json={"email":"bob@example.com","password":PASSWORD,"role":"candidate"}).status_code == 409
    assert h.client.get("/admin/users?include_archived=true").json()["total"] == total_before


def test_user_search_pagination_and_role_controls(administrator):
    h = administrator
    assert h.client.get("/admin/users?kind=candidate").json()["total"] == 2
    page = h.client.get("/admin/users?limit=1&offset=1").json()
    assert len(page["items"])==1 and page["total"]==4
    assert h.client.get("/admin/users?q=bob").json()["items"][0]["email"] == "bob@example.com"
    manager = h.users["manager"].id
    assert h.client.post(f"/admin/users/{manager}/roles", headers=h.headers, json={"role":"hr"}).status_code == 200
    assert h.client.delete(f"/admin/users/{manager}/roles/hr", headers=h.headers).status_code == 200
    assert h.client.get("/admin/summary").json()["users"] == 4


def test_initial_setup_is_token_protected_and_one_time(harness, monkeypatch):
    h = harness
    prepare_state(h, monkeypatch)
    assert h.client.get("/setup/status").json()=={"enabled":True,"completed":False}
    body={"token":SETUP_TOKEN,"email":"initial-admin@example.com","password":PASSWORD}
    assert h.client.post("/setup/admin", json=body).status_code == 403
    assert h.client.post("/setup/admin", headers={"Origin":ORIGIN}, json={**body,"token":"incorrect-key"}).status_code==403
    created=h.client.post("/setup/admin", headers={"Origin":ORIGIN}, json=body)
    assert created.status_code==201
    assert h.client.get("/setup/status").json()=={"enabled":False,"completed":True}
    assert h.client.post("/setup/admin", headers={"Origin":ORIGIN}, json={**body,"email":"second@example.com"}).status_code==409
    user=h.db.get(User,created.json()["id"])
    soft_delete(h.db,user)
    h.db.commit()
    assert h.client.get("/setup/status").json()["enabled"] is False


def test_setup_is_disabled_without_private_key_and_does_not_promote_existing_users(harness, monkeypatch):
    h=harness
    prepare_state(h,monkeypatch)
    h.settings.bootstrap_token=None
    assert h.client.get("/setup/status").json()["enabled"] is False
    h.settings.bootstrap_token=SecretStr(SETUP_TOKEN)
    response=h.client.post("/setup/admin",headers={"Origin":ORIGIN},json={"token":SETUP_TOKEN,"email":"hr@example.com","password":PASSWORD})
    assert response.status_code==409
    assert h.db.scalar(select(Administrator)) is None
    assert h.client.get("/setup/status").json()["enabled"] is True


def test_seed_creates_the_first_admin_once_and_is_safe_to_rerun(harness, monkeypatch):
    h = harness
    prepare_state(h, monkeypatch)
    assert seed(h.db, "Seeded-Admin@Example.com", PASSWORD) == "created"
    user = h.db.scalar(select(User).where(User.email == "seeded-admin@example.com"))
    assert h.db.scalar(select(Administrator).where(Administrator.user_id == user.id)) is not None
    signed_in = h.client.post("/auth/login", headers={"Origin": ORIGIN}, json={"email": "seeded-admin@example.com", "password": PASSWORD})
    assert signed_in.status_code == 200 and "hr" in signed_in.json()["roles"] and signed_in.json()["is_admin"]
    # Every later deploy runs it again: nothing changes, and /setup is closed.
    assert seed(h.db, "another-admin@example.com", PASSWORD) == "skipped"
    assert h.db.scalar(select(User).where(User.email == "another-admin@example.com")) is None
    assert h.client.get("/setup/status").json() == {"enabled": False, "completed": True}


def test_seed_refuses_bad_input_and_never_promotes_an_existing_account(harness, monkeypatch):
    h = harness
    with pytest.raises(setup_service.SetupError) as error:
        seed(h.db, "first-admin@example.com", PASSWORD)
    assert error.value.status == 503  # migrations have not created the setup row
    prepare_state(h, monkeypatch)
    for email, password, status in [("not-an-email", PASSWORD, 422), ("first-admin@example.com", "short", 422),
            ("hr@example.com", PASSWORD, 409)]:
        with pytest.raises(setup_service.SetupError) as error:
            seed(h.db, email, password)
        assert error.value.status == status
    assert h.db.scalar(select(Administrator)) is None


def test_display_datetime_uses_requested_seconds_format_and_malaysia_timezone():
    assert display_datetime(datetime(2026,11,27,4,9,48,999999,tzinfo=UTC)) == "2026-11-27 12:09:48"
    assert display_datetime(None) is None


def test_assignment_listing_never_looks_up_candidate_application(administrator, monkeypatch):
    h=administrator
    vacancy=h.client.post('/admin/vacancies',headers=h.headers,json={'title':'Assignment regression role'}).json()
    # The creator's assignment is made with the vacancy.
    identifier=h.db.scalar(select(VacancyAssignment.id).where(VacancyAssignment.vacancy_id==vacancy['id'],VacancyAssignment.user_id==h.users['hr'].id))
    assert identifier is not None
    def forbidden(*args):
        raise AssertionError('Staff assignments must not query application recommendations')
    monkeypatch.setattr(application_overview,'for_application',forbidden)
    for suffix in ('','?include_archived=true'):
        listing=h.client.get('/admin/assignments'+suffix)
        assert listing.status_code==200,listing.text
        row=next(item for item in listing.json()['items'] if item['id']==identifier)
        assert row['user_id']==h.users['hr'].id and row['vacancy_id']==vacancy['id']
        assert 'recommendation' not in row and 'decision' not in row


def test_admin_vacancy_overview_is_read_only_and_unscoped(administrator):
    h = administrator
    vacancy = h.client.post("/admin/vacancies", headers=h.headers, json={"title": "Overview role"}).json()
    data = h.client.get(f"/admin/vacancies/{vacancy['id']}/overview")
    assert data.status_code == 200
    body = data.json()
    config = body["configuration"]
    assert body["title"] == "Overview role" and config["status"] == "draft"
    assert [v["id"] for v in body["versions"]] == [config["id"]]
    assert body["rules"] == [] and body["questionnaire"] is None and body["interview_sets"] == [] and body["criterion_names"] == {}

    job = ProcessingJob(requested_by_id=h.users["hr"].id, vacancy_id=vacancy["id"], task_type="interview.generate",
        payload={"configuration_id": config["id"]}, payload_hash="0" * 64, idempotency_hash="1" * 64, status="succeeded", max_attempts=1)
    h.db.add(job); h.db.flush()
    question = {"question": "Walk me through a recent fix.", "topic": "Debugging", "purpose": "Problem solving",
        "criterion_ids": [], "expected_indicators": ["Clear steps"], "follow_ups": ["What would you change?"]}
    h.db.add(InterviewQuestionSet(job_id=job.id, configuration_id=config["id"], data={"questions": [question], "assumptions": []}))
    h.db.commit()
    sets = h.client.get(f"/admin/vacancies/{vacancy['id']}/overview?version_id={config['id']}").json()["interview_sets"]
    assert len(sets) == 1 and sets[0]["saved"] is False and sets[0]["questions"][0]["question"] == question["question"]

    assert h.client.get("/admin/vacancies/999999/overview").status_code == 404
    assert h.client.get(f"/admin/vacancies/{vacancy['id']}/overview?version_id=999999").status_code == 404
    h.login(who="manager")
    assert h.client.get(f"/admin/vacancies/{vacancy['id']}/overview").status_code == 403


def test_staff_archived_vacancies_are_hidden_unless_archived_are_included(administrator):
    h = administrator
    identifier = h.client.post("/admin/vacancies", headers=h.headers, json={"title": "Read-only vacancy"}).json()["id"]
    listed = lambda query="": [row["id"] for row in h.client.get(f"/admin/vacancies{query}").json()["items"]]
    count = lambda: h.client.get("/admin/summary").json()["vacancies"]
    before = count()
    assert identifier in listed()
    # Staff archive makes the vacancy read-only without soft-deleting it.
    vacancy_service.archive(h.db, vacancy_service.administered(h.db, identifier, lock=True), actor_id=h.users["hr"].id)
    assert identifier not in listed() and count() == before - 1
    archived = [row for row in h.client.get("/admin/vacancies?include_archived=true").json()["items"] if row["id"] == identifier]
    assert archived and archived[0]["vacancy_status"] == "archived" and archived[0]["deleted_at"] is None


def test_admin_can_close_and_reopen_vacancy_intake(administrator):
    from test_vacancies import approve, created, headers

    h = administrator
    vacancy, version, staff = created(h, with_scorecard=True)
    vacancy_id = vacancy["id"]
    admin_url = f"/admin/vacancies/{vacancy_id}/intake"
    assert h.client.put(admin_url, headers=staff, json={"closed": True}).status_code == 409
    assert approve(h, vacancy, version, staff).status_code == 200

    application = Application(candidate_user_id=h.users["bob"].id, vacancy_id=vacancy_id)
    h.db.add(application)
    h.db.commit()
    assert h.client.put(admin_url, json={"closed": True}).status_code == 403
    assert h.client.put(admin_url, headers=headers(h, "manager"), json={"closed": True}).status_code == 403
    staff = headers(h)
    closed = h.client.put(admin_url, headers=staff, json={"closed": True})
    assert closed.status_code == 200, closed.text

    def vacancy_row():
        rows = h.client.get("/admin/vacancies").json()["items"]
        return next(row for row in rows if row["id"] == vacancy_id)

    assert vacancy_row()["vacancy_status"] == "approved"
    assert vacancy_row()["intake_closed_at"] == closed.json()["intake_closed_at"]
    assert closed.json()["intake_closed_at"] is not None
    assert h.client.get(f"/staff/vacancies/{vacancy_id}").json()["intake_closed_at"] is not None
    assert application.id in {row["id"] for row in h.client.get("/admin/applications").json()["items"]}

    reopened = h.client.put(admin_url, headers=staff, json={"closed": False})
    assert reopened.status_code == 200 and vacancy_row()["intake_closed_at"] is None
