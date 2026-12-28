"""Project documents for AI drafting come from the vacancy's Knowledge Base; the private per-person picker is retired.

Uploads reuse the library pipeline (reading stays queued here; no worker or model calls).
"""
from types import SimpleNamespace

from test_auth import harness  # noqa: F401
from test_documents import docx
from test_library import prepare
from prompt_utils import prompt_data
from test_prompt_templates import Provider
from test_scorecards import snapshot as card_snapshot, output as card_output
from test_vacancies import created, BASE
from app.agents import scorecard_drafting
from app.models import VacancyConfiguration
from app.models.drafting import VacancyDraftApplication
from app.models.scorecard import ScorecardApplication
from app.models.workflow import ProcessingJob
from app.services import vacancy_context, vacancy_knowledge


def test_the_private_document_picker_is_retired(harness, monkeypatch):
    h = harness
    vacancy, version, _ = created(h)
    head = prepare(h, monkeypatch)
    url = f"{BASE}/{vacancy['id']}/versions/{version['id']}/context-documents"
    assert h.client.get(url).status_code == 404
    assert h.client.post(url, headers=head, json={"document_id": 1}).status_code in (404, 405)


def test_files_still_reading_are_left_out_and_the_snapshot_is_shared(harness, monkeypatch):
    h = harness
    vacancy, version, _ = created(h)
    head = prepare(h, monkeypatch)
    monkeypatch.setattr(vacancy_knowledge, "get_settings", lambda: h.settings)
    monkeypatch.setattr(vacancy_context, "get_settings", lambda: h.settings)
    sent = h.client.post(f"/staff/knowledge/{vacancy['id']}/files", headers={**head, "Idempotency-Key": "kb-context-0001"},
                         files={"file": ("Overview.docx", docx(), "application/octet-stream")})
    assert sent.status_code == 201 and sent.json()["items"][0]["state"] == "reading"
    record = h.db.get(VacancyConfiguration, version["id"])
    frozen = vacancy_context.snapshot(h.db, SimpleNamespace(id=vacancy["id"]), record, h.users["hr"].id)
    # The backend never waits on reading: such files are simply not searched (the page waits instead).
    assert frozen.shared and frozen.sources == [] and frozen.configuration_id == record.id
    assert vacancy_context.problems(h.db, frozen, record, h.users["hr"].id) == []


def test_scorecard_prompt_carries_knowledge_base_passages_as_background_data():
    provider = Provider(card_output())
    passages = [{"filename": "Overview.docx", "text": "The platform runs on FastAPI and PostgreSQL.", "chunk_id": 7,
                 "document_id": 3, "version_id": 4}]
    scorecard_drafting.draft(SimpleNamespace(check=lambda: None), card_snapshot(), passages=passages, provider=provider)
    system, user = provider.messages[0][0]["content"], provider.messages[0][1]["content"]
    sent = prompt_data(user)["project_passages"]
    # Only the text and its file reach the model; ids and other fields stay out of the prompt.
    assert sent == [{"file": "Overview.docx", "text": "The platform runs on FastAPI and PostgreSQL."}]
    assert "never create a mandatory rule from a passage" in " ".join(system.split())
    scorecard_drafting.draft(SimpleNamespace(check=lambda: None), card_snapshot(), provider=provider)
    assert prompt_data(provider.messages[1][1]["content"])["project_passages"] == []


def drafted(h, version, task, sources, *, shared=True, status="succeeded", **payload):
    """An AI draft of this version (finished by default) whose job read the given (document_id, version_id) files."""
    job = ProcessingJob(requested_by_id=h.users["hr"].id, vacancy_id=version["vacancy_id"], task_type=task,
        payload={"configuration_id": version["id"], **payload, "context": {"shared": shared, "sources": [
            {"selection_id": 1, "document_id": d, "version_id": v, "index_job_id": 1} for d, v in sources]}},
        payload_hash="x" * 64, idempotency_hash=f"{task}-{sources}-{shared}-{status}-{payload}".ljust(64, "0")[:64], status=status, max_attempts=1)
    h.db.add(job); h.db.commit()
    return job


def applied(h, version, receipts, task, sources, *, shared=True, **payload):
    """A saved AI draft of this version whose job read the given (document_id, version_id) files."""
    job = drafted(h, version, task, sources, shared=shared, **payload)
    h.db.add(receipts(job_id=job.id, configuration_id=version["id"], applied_revision=job.id, applied_by=h.users["hr"].id))
    h.db.commit()
    return job


def test_reminds_about_files_the_saved_ai_drafts_did_not_read(harness, monkeypatch):
    h = harness
    vacancy, version, _ = created(h)
    prepare(h, monkeypatch)
    version = {**version, "vacancy_id": vacancy["id"]}
    url = f"/staff/knowledge/{vacancy['id']}/versions/{version['id']}/unused"
    ready = [vacancy_context.FrozenSource(selection_id=1, document_id=11, version_id=21, index_job_id=31),
             vacancy_context.FrozenSource(selection_id=2, document_id=12, version_id=22, index_job_id=32)]
    monkeypatch.setattr(vacancy_context, "sources", lambda db, vacancy_id: ready)
    monkeypatch.setattr(vacancy_context.library_store, "version",
                        lambda db, identifier: SimpleNamespace(original_filename=f"file-{identifier}.pdf"))
    # Nothing drafted by AI yet: nothing to remind about.
    assert h.client.get(url).json() == {"description": None, "scorecard": None}
    # The description read the first file; the second was added afterwards.
    applied(h, version, VacancyDraftApplication, "vacancy.generate", [(11, 21)], short_brief="Build the HR app.")
    # The scorecard came from before the Knowledge Base, so it read none of its files.
    applied(h, version, ScorecardApplication, "scorecard.generate", [(11, 21)], shared=False)
    base = {"short_brief": "Build the HR app.", "then_scorecard": False, "running": False}
    assert h.client.get(url).json() == {"description": {"unread": [{"id": 2, "title": "file-22.pdf"}], "waiting": None, **base},
        "scorecard": {"unread": [{"id": 1, "title": "file-21.pdf"}, {"id": 2, "title": "file-22.pdf"}], "waiting": None, "running": False}}
    # "Update description and scorecard" is drafting: the card shows it is on its way.
    writing = drafted(h, version, "vacancy.generate", [(11, 21), (12, 22)], status="queued", then_scorecard=True)
    assert h.client.get(url).json()["description"] == {"unread": [{"id": 2, "title": "file-22.pdf"}], "waiting": None,
        **base, "running": True, "then_scorecard": True}
    # It finished reading every file but was never saved: staff only need to save it, then the scorecard follows.
    writing.status = "succeeded"; h.db.commit()
    assert h.client.get(url).json()["description"] == {"unread": [{"id": 2, "title": "file-22.pdf"}], "waiting": writing.id,
        **base, "then_scorecard": True}
    # A newer version of a file counts as unread too, and the waiting draft did not read it.
    ready[0] = ready[0].model_copy(update={"version_id": 23})
    assert h.client.get(url).json()["description"] == {
        "unread": [{"id": 1, "title": "file-23.pdf"}, {"id": 2, "title": "file-22.pdf"}], "waiting": None, **base}
    assert h.client.get(f"/staff/knowledge/{vacancy['id']}/versions/999999/unused").status_code == 404


def test_approval_warns_about_finished_drafts_that_were_never_saved(harness, monkeypatch):
    h = harness
    vacancy, version, _ = created(h)
    prepare(h, monkeypatch)
    version = {**version, "vacancy_id": vacancy["id"]}
    url = f"{BASE}/{vacancy['id']}/versions/{version['id']}/drafting/unsaved"
    assert h.client.get(url).json() == {"description": None, "scorecard": None}
    description = drafted(h, version, "vacancy.generate", [])
    card = applied(h, version, ScorecardApplication, "scorecard.generate", [])
    # The description draft was never kept and saved; the scorecard was applied.
    assert h.client.get(url).json() == {"description": description.id, "scorecard": None}
    # Saving a later draft settles the earlier one too.
    applied(h, version, VacancyDraftApplication, "vacancy.revise", [])
    assert h.client.get(url).json() == {"description": None, "scorecard": None}
    # A newer scorecard proposal left unapplied is reported again.
    newer = drafted(h, version, "scorecard.revise", [])
    assert newer.id > card.id and h.client.get(url).json()["scorecard"] == newer.id
    assert h.client.get(f"{BASE}/{vacancy['id']}/versions/999999/drafting/unsaved").status_code == 404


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
