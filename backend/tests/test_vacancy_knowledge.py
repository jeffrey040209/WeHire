"""Vacancy Knowledge Base: files shared with everyone on the vacancy, live reading status, read-only archive.

Uploads reuse the library pipeline; reading stays queued here (no worker or model calls).
"""
from sqlalchemy import select

from test_auth import harness, ORIGIN  # noqa: F401
from test_documents import docx
from test_library import prepare
from test_vacancies import created, headers
from app.core.file_names import MAX_NAME, numbered
from app.models import Vacancy, VacancyAssignment
from app.models.vacancy_context import VacancyKnowledgeDocument
from app.services import vacancy_knowledge


def test_files_are_shared_with_the_vacancy_and_archive_is_read_only(harness, monkeypatch):
    h = harness
    vacancy, _, _ = created(h)
    head = prepare(h, monkeypatch)
    monkeypatch.setattr(vacancy_knowledge, "get_settings", lambda: h.settings)
    base = f"/staff/knowledge/{vacancy['id']}"

    listed = h.client.get("/staff/knowledge").json()
    assert any(v["id"] == vacancy["id"] and v["count"] == 0 for v in listed["vacancies"])
    assert "topics" not in listed and listed["max_bytes"] > 0

    # Built once: zip entries carry the current time, so a second build can differ and fail the replay check.
    upload = docx()
    sent = h.client.post(f"{base}/files", headers={**head, "Idempotency-Key": "kb-upload-0001"},
                         files={"file": ("API guidelines.docx", upload, "application/octet-stream")})
    assert sent.status_code == 201, sent.text
    item = sent.json()["items"][0]
    assert item["kind"] == "file" and item["title"] == "API guidelines.docx" and item["state"] == "reading"
    assert "topic" not in item and item["added_by"] == "Hr Example"
    assert item["reading"]["stage"] == "queued" and item["reading"]["elapsed"] >= 0
    # A replayed upload is not added twice.
    again = h.client.post(f"{base}/files", headers={**head, "Idempotency-Key": "kb-upload-0001"},
                          files={"file": ("API guidelines.docx", upload, "application/octet-stream")})
    assert again.status_code == 201 and len(again.json()["items"]) == 1
    assert sent.json()["saved_as"] == again.json()["saved_as"] == "API guidelines.docx"

    # The identical file under another name is not added or read again: the answer names the file it matches.
    same = h.client.post(f"{base}/files", headers={**head, "Idempotency-Key": "kb-upload-0002"},
                         files={"file": ("Copy of guidelines.docx", upload, "application/octet-stream")})
    assert same.status_code == 201 and same.json()["duplicate_of"] == {"id": item["id"], "title": "API guidelines.docx"}
    assert len(same.json()["items"]) == 1 and "saved_as" not in same.json()

    # A different file under the same name (any letter case) is kept with a number; a retry keeps its number.
    body = '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>{}</w:t></w:r></w:p></w:body></w:document>'
    versions = {key: docx(document=body.format(f"Guidelines draft {key}").encode()) for key in ("kb-upload-0003", "kb-upload-0004")}
    for n, key in ((1, "kb-upload-0003"), (1, "kb-upload-0003"), (2, "kb-upload-0004")):
        copy = h.client.post(f"{base}/files", headers={**head, "Idempotency-Key": key},
                             files={"file": ("api GUIDELINES.docx", versions[key], "application/octet-stream")})
        assert copy.status_code == 201, copy.text
        assert copy.json()["saved_as"] == f"api GUIDELINES ({n}).docx"
    titles = [i["title"] for i in copy.json()["items"]]
    assert sorted(titles) == ["API guidelines.docx", "api GUIDELINES (1).docx", "api GUIDELINES (2).docx"]
    for extra in copy.json()["items"]:
        if extra["title"] != "API guidelines.docx":
            assert h.client.delete(f"{base}/items/{extra['id']}", headers=head).status_code == 200

    # Topics and links were removed: there is no way to change a topic or add a link.
    assert h.client.patch(f"{base}/items/{item['id']}", headers=head, json={"topic": "roadmap"}).status_code == 405
    assert h.client.post(f"{base}/links", headers=head, json={"url": "https://wiki.example.com/atlas"}).status_code in (404, 405)

    # A hiring manager assigned to the vacancy sees and downloads the HR user's file; an unassigned one cannot.
    file_id = item["id"]
    manager = headers(h, "manager")
    assert h.client.get(base).status_code == 404
    h.db.add(VacancyAssignment(user_id=h.users["manager"].id, vacancy_id=vacancy["id"]))
    h.db.commit()
    shared = h.client.get(base).json()
    assert [i["kind"] for i in shared["items"]] == ["file"] and shared["editable"]
    got = h.client.get(f"{base}/items/{file_id}/download")
    assert got.status_code == 200 and got.content == upload and "API%20guidelines.docx" in got.headers["content-disposition"]

    # Removing takes it out of the vacancy only; the count follows.
    assert h.client.delete(f"{base}/items/{file_id}", headers=manager).json()["items"] == []
    removed = h.db.scalar(select(VacancyKnowledgeDocument).where(VacancyKnowledgeDocument.id == file_id)
                          .execution_options(include_deleted=True))
    assert removed.removed_by == h.users["manager"].id and removed.deleted_at is not None
    assert next(v for v in h.client.get("/staff/knowledge").json()["vacancies"] if v["id"] == vacancy["id"])["count"] == 0

    # Archived vacancies keep their files readable but take no changes.
    h.db.get(Vacancy, vacancy["id"]).status = "archived"
    h.db.commit()
    assert h.client.get(base).json()["editable"] is False
    assert vacancy["id"] not in {v["id"] for v in h.client.get("/staff/knowledge").json()["vacancies"]}
    assert h.client.post(f"{base}/files", headers={**manager, "Idempotency-Key": "kb-upload-0002"},
                         files={"file": ("Roadmap.docx", docx(), "application/octet-stream")}).status_code == 409
    assert h.client.get("/staff/knowledge/999999").status_code == 404
    assert h.client.get(base, headers={"Origin": ORIGIN}).status_code == 200


def test_a_repeated_name_gets_the_next_free_number_before_its_extension():
    taken = ["Plan.pdf", "plan (1).pdf"]
    assert numbered("Overview.pdf", taken) == "Overview.pdf"
    assert numbered("PLAN.pdf", taken) == "PLAN (2).pdf"
    assert numbered("notes", ["notes"]) == "notes (1)"
    assert numbered("my.report.v2.docx", ["my.report.v2.docx"]) == "my.report.v2 (1).docx"
    long = "x" * 251 + ".pdf"
    renamed = numbered(long, [long])
    assert len(renamed) == MAX_NAME and renamed.endswith(" (1).pdf")

