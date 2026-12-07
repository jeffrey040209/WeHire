"""Vacancy project-context selections: privacy, persistence, removal and draft immutability.

Uploads reuse the private library pipeline (indexing stays queued here; no worker or model calls).
"""
import pytest
from sqlalchemy import func, select

from test_auth import harness, ORIGIN  # noqa: F401
from test_documents import docx, pdf
from test_library import prepare
from test_vacancies import approve, created, headers, BASE
from app.models import VacancyAssignment
from app.models.library import LibraryDocument
from app.models.vacancy_context import VacancyContextDocument
from app.services import vacancy_context


def context_url(vacancy, version):
    return f"{BASE}/{vacancy['id']}/versions/{version['id']}/context-documents"


def library_upload(h, head, key, name="project.docx", data=None, document_id=None):
    path = f"/staff/documents/{document_id}/versions" if document_id else "/staff/documents"
    response = h.client.post(path, headers={**head, "Idempotency-Key": key},
        files={"file": (name, data or docx(), "application/octet-stream")})
    assert response.status_code == 201, response.text
    return response.json()


def setup(h, monkeypatch):
    vacancy, version, _ = created(h)
    head = prepare(h, monkeypatch)  # signs in again, so use its fresh CSRF token
    monkeypatch.setattr(vacancy_context, "get_settings", lambda: h.settings)
    return vacancy, version, head


def test_selection_persists_replays_and_reports_processing(harness, monkeypatch):
    h = harness
    vacancy, version, head = setup(h, monkeypatch)
    url = context_url(vacancy, version)
    empty = h.client.get(url).json()
    assert empty["items"] == [] and empty["editable"] is True
    # No documents: structured drafting can use the brief alone.
    assert empty["drafting"] == {"available": True, "inputs_ready": True, "mode": "brief_only",
        "blocking_selection_ids": [], "dependency": None}
    document = library_upload(h, head, "context-upload-001")
    first = h.client.post(url, headers=head, json={"document_id": document["id"]})
    assert first.status_code == 200, first.text
    assert h.client.post(url, headers=head, json={"document_id": document["id"]}).status_code == 200  # replay
    assert h.db.scalar(select(func.count()).select_from(VacancyContextDocument)) == 1
    item = h.client.get(url).json()["items"][0]  # persisted: a fresh read returns the same selection
    assert item["owned"] and item["filename"] == "project.docx" and item["version"] == 1
    assert item["state"] == "processing"
    listing = h.client.get(url).json()
    assert listing["drafting"]["inputs_ready"] is False and listing["drafting"]["blocking_selection_ids"] == [item["id"]]
    assert h.client.post(url, headers={"Origin": ORIGIN}, json={"document_id": document["id"]}).status_code == 403  # CSRF
    assert h.client.post(url, headers=head, json={"document_id": "1"}).status_code == 422  # strict integer IDs


def test_private_documents_are_not_shared_and_removal_never_archives(harness, monkeypatch):
    h = harness
    vacancy, version, head = setup(h, monkeypatch)
    url = context_url(vacancy, version)
    document = library_upload(h, head, "context-upload-002")
    selection = h.client.post(url, headers=head, json={"document_id": document["id"]}).json()["items"][0]
    # An unassigned staff member cannot see the vacancy context at all.
    manager = headers(h, "manager")
    assert h.client.get(url).status_code == 404
    h.db.add(VacancyAssignment(user_id=h.users["manager"].id, vacancy_id=vacancy["id"])); h.db.commit()
    seen = h.client.get(url).json()
    # Assigned colleagues see a redacted entry only: no filename, document ID or state details.
    assert seen["items"] == [{"id": selection["id"], "selected_at": selection["selected_at"], "owned": False,
        "state": "private", "message": vacancy_context.STATE_MESSAGES["private"]}]
    assert seen["drafting"]["inputs_ready"] is False
    # Selecting someone else's private document, or reading it through the library, is refused.
    assert h.client.post(url, headers=manager, json={"document_id": document["id"]}).status_code == 404
    assert h.client.get(f"/staff/documents/{document['id']}").status_code == 404
    assert h.client.post(f"{url}/{selection['id']}/use-latest", headers=manager).status_code == 404
    # Any assigned colleague may remove the selection; replays are idempotent.
    removed = h.client.delete(f"{url}/{selection['id']}", headers=manager)
    assert removed.status_code == 200 and removed.json()["items"] == []
    assert h.client.delete(f"{url}/{selection['id']}", headers=manager).status_code == 200
    assert h.client.delete(f"{url}/999999", headers=manager).status_code == 404
    # The library document is untouched and remains private to its owner.
    head = headers(h)
    assert h.client.get(f"/staff/documents/{document['id']}").status_code == 200
    assert h.db.scalar(select(LibraryDocument.deleted_at).where(LibraryDocument.id == document["id"])) is None
    row = h.db.scalar(select(VacancyContextDocument).execution_options(include_deleted=True))
    assert row.deleted_at is not None and row.removed_by == h.users["manager"].id
    headers(h, "bob")
    assert h.client.get(url).status_code == 403  # candidates have no staff access


def test_newer_upload_is_reported_not_substituted_and_archive_is_unavailable(harness, monkeypatch):
    h = harness
    vacancy, version, head = setup(h, monkeypatch)
    url = context_url(vacancy, version)
    document = library_upload(h, head, "context-upload-003")
    selection = h.client.post(url, headers=head, json={"document_id": document["id"]}).json()["items"][0]
    library_upload(h, head, "context-upload-004", "project.pdf", pdf(), document["id"])
    outdated = h.client.get(url).json()["items"][0]
    assert outdated["state"] == "outdated" and outdated["version"] == 1 and outdated["latest_version"] == 2
    repinned = h.client.post(f"{url}/{selection['id']}/use-latest", headers=head).json()["items"][0]
    assert repinned["id"] != selection["id"] and repinned["version"] == 2 and repinned["filename"] == "project.pdf"
    assert h.db.scalar(select(func.count()).select_from(VacancyContextDocument).execution_options(include_deleted=True)) == 2
    assert h.client.post(f"/staff/documents/{document['id']}/archive", headers=head).status_code == 200
    gone = h.client.get(url).json()["items"][0]
    assert gone["state"] == "unavailable" and gone["filename"] is None
    assert h.client.post(url, headers=head, json={"document_id": document["id"]}).status_code == 404


def test_approved_versions_and_archived_vacancies_are_read_only(harness, monkeypatch):
    h = harness
    vacancy, version, _ = created(h, with_scorecard=True)
    head = prepare(h, monkeypatch)
    monkeypatch.setattr(vacancy_context, "get_settings", lambda: h.settings)
    url = context_url(vacancy, version)
    document = library_upload(h, head, "context-upload-005")
    selection = h.client.post(url, headers=head, json={"document_id": document["id"]}).json()["items"][0]
    version = h.client.get(f"{BASE}/{vacancy['id']}").json()["versions"][0]
    assert approve(h, vacancy, version, head).status_code == 200
    listing = h.client.get(url).json()
    assert listing["editable"] is False and len(listing["items"]) == 1  # retained with the approved snapshot
    assert h.client.post(url, headers=head, json={"document_id": document["id"]}).status_code == 409
    assert h.client.delete(f"{url}/{selection['id']}", headers=head).status_code == 409
    assert h.client.post(f"{BASE}/{vacancy['id']}/archive", headers=head).status_code == 200
    assert h.client.delete(f"{url}/{selection['id']}", headers=head).status_code == 409


def test_selection_limit(harness, monkeypatch):
    h = harness
    vacancy, version, head = setup(h, monkeypatch)
    monkeypatch.setattr(vacancy_context, "MAX_SELECTIONS", 1)
    url = context_url(vacancy, version)
    one, two = library_upload(h, head, "context-upload-006"), library_upload(h, head, "context-upload-007", "two.docx")
    assert h.client.post(url, headers=head, json={"document_id": one["id"]}).status_code == 200
    assert h.client.post(url, headers=head, json={"document_id": two["id"]}).status_code == 409


def test_retrieval_query_uses_role_details_only_and_is_bounded():
    record = type("Record", (), {"title": "Junior AI Engineer", "seniority": "junior", "employment_type": "full_time",
        "location": "Kuala  Lumpur", "jd": "Build an internal\nchatbot.", "responsibilities": "x " * 5000})()
    query = vacancy_context.retrieval_query(record)
    assert query.startswith("Role: Junior AI Engineer\nSeniority: junior\nEmployment type: full time\n"
        "Location: Kuala Lumpur\nRole brief: Build an internal chatbot.\nResponsibilities: x x")
    assert len(query) <= vacancy_context.QUERY_LIMIT
    blank = type("Record", (), {"title": "AI Engineer", "seniority": "", "employment_type": "", "location": "",
        "jd": "", "responsibilities": ""})()
    assert vacancy_context.retrieval_query(blank) == "Role: AI Engineer"


@pytest.mark.parametrize("who", ["hr", "manager"])
def test_both_staff_roles_can_use_their_own_documents(harness, monkeypatch, who):
    h = harness
    vacancy, version, _ = created(h)
    if who == "manager":
        h.db.add(VacancyAssignment(user_id=h.users["manager"].id, vacancy_id=vacancy["id"])); h.db.commit()
    head = {**prepare(h, monkeypatch), **headers(h, who)}
    monkeypatch.setattr(vacancy_context, "get_settings", lambda: h.settings)
    document = library_upload(h, head, f"context-upload-{who}-1")
    response = h.client.post(context_url(vacancy, version), headers=head, json={"document_id": document["id"]})
    assert response.status_code == 200 and response.json()["items"][0]["owned"] is True
