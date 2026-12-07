"""Drafting inputs over real pgvector indexes with synthetic embeddings; no provider calls."""
from types import SimpleNamespace

import pytest

from test_jobs_postgresql import queue  # noqa: F401
from test_admin_concurrency import isolated_admin_engine  # noqa: F401
from test_documents import docx
from test_library_postgresql import prepare, upload, worker
from app.schemas.vacancy import RoleBriefInput, UpdateRoleBriefInput
from app.services import library, rag_providers, recruitment_pipeline, vacancies, vacancy_context as service
from app.services.rag_providers import EmbeddingResponse


class Embedding:
    """Deterministic synthetic vectors. The library suite separately asserts no DB transaction is
    held during provider calls; that strict pool check races with lease heartbeats here."""
    def __init__(self): self.calls = 0
    def embed(self, texts, *, context):
        self.calls += 1
        return EmbeddingResponse(vectors=[[1., 0., 0.] for _ in texts], input_tokens=13, total_tokens=13)


def drain(q):
    w = worker(q)
    for _ in range(10):
        if not w.tick(): return


def setup(q, monkeypatch):
    prepare(q, monkeypatch, True)
    provider = Embedding()
    monkeypatch.setattr(rag_providers, "embedding_provider", lambda settings: provider)
    monkeypatch.setattr(service, "get_settings", lambda: q.settings)
    monkeypatch.setattr(recruitment_pipeline, "enabled", lambda: False)  # no unrelated scorecard jobs
    with q.sessions() as db:
        view = vacancies.create(db, RoleBriefInput(title="Junior AI Engineer", seniority="junior",
            jd="Build an internal chatbot.", responsibilities="Implement retrieval features.",
            location="Kuala Lumpur", employment_type="full_time"), q.user_id)
    return provider, view["id"], view["versions"][0]["id"]


def scope(q, db, vacancy_id, version_id):
    vacancy = vacancies.scoped(db, vacancy_id, q.user_id, lock=True)
    return vacancy, vacancies.get_version(db, vacancy, version_id)


def test_ready_sources_are_frozen_and_retrieval_is_scoped(queue, monkeypatch):
    q = queue
    provider, vacancy_id, version_id = setup(q, monkeypatch)
    selected, other = upload(q), upload(q, "context-other-001", docx(), "other.docx")
    with q.sessions() as db:  # Processing blocks drafting with documents; nothing is substituted.
        listing = service.select(db, *scope(q, db, vacancy_id, version_id), selected.doc, q.user_id)
        assert listing["items"][0]["state"] == "processing" and not listing["drafting"]["inputs_ready"]
        with pytest.raises(service.ContextError) as error:
            service.snapshot(db, *scope(q, db, vacancy_id, version_id), q.user_id)
        assert error.value.status == 409
        db.rollback()
    drain(q)
    ctx = SimpleNamespace(check=lambda: None, data_sessions=q.sessions)
    with q.sessions() as db:
        vacancy, record = scope(q, db, vacancy_id, version_id)
        listing = service.listing(db, vacancy, record, q.user_id)
        assert listing["items"][0]["state"] == "ready" and listing["drafting"]["inputs_ready"]
        frozen = service.snapshot(db, vacancy, record, q.user_id)
        assert [s.document_id for s in frozen.sources] == [selected.doc]
        assert frozen.sources[0].version_id == selected.version and frozen.query.startswith("Role: Junior AI Engineer\nSeniority: junior")
        assert service.problems(db, frozen, record, q.user_id) == []
        result = service.retrieve(db, frozen, record, q.user_id, context=ctx)
        # Only the selected, frozen version is searched; the unselected document never appears.
        assert result["items"] and {i["version_id"] for i in result["items"]} == {selected.version}
        assert other.doc not in {i["document_id"] for i in result["items"]}
    assert provider.calls == 3  # two index batches plus one query embedding


def test_changed_archived_and_edited_inputs_are_detected_before_use(queue, monkeypatch):
    q = queue
    _, vacancy_id, version_id = setup(q, monkeypatch)
    item = upload(q)
    drain(q)
    with q.sessions() as db:
        vacancy, record = scope(q, db, vacancy_id, version_id)
        service.select(db, vacancy, record, item.doc, q.user_id)
        frozen = service.snapshot(db, *scope(q, db, vacancy_id, version_id), q.user_id)
        db.rollback()
    replacement = upload(q, "context-replacement-001", docx(), "project.docx", item.doc)
    with q.sessions() as db:  # A newer upload is reported, never silently used.
        vacancy, record = scope(q, db, vacancy_id, version_id)
        assert service.problems(db, frozen, record, q.user_id) == ["source_changed"]
        assert service.listing(db, vacancy, record, q.user_id)["items"][0]["state"] == "outdated"
        with pytest.raises(service.ContextError):
            service.retrieve(db, frozen, record, q.user_id)
        db.rollback()
        listing = service.use_latest(db, *scope(q, db, vacancy_id, version_id), frozen.sources[0].selection_id, q.user_id)
        assert listing["items"][0]["version_id"] == replacement.version
        assert service.problems(db, frozen, scope(q, db, vacancy_id, version_id)[1], q.user_id) == ["selection_changed"]
        db.rollback()
    drain(q)
    with q.sessions() as db:
        vacancy, record = scope(q, db, vacancy_id, version_id)
        current = service.snapshot(db, vacancy, record, q.user_id)
        assert current.sources[0].version_id == replacement.version
        db.rollback()
        library.archive(db, item.doc, q.user_id)
        vacancy, record = scope(q, db, vacancy_id, version_id)
        assert service.problems(db, current, record, q.user_id) == ["source_unavailable"]
        db.rollback()
    with q.sessions() as db:  # Editing the brief makes any earlier drafting snapshot stale.
        vacancy, record = scope(q, db, vacancy_id, version_id)
        vacancies.save_brief(db, vacancy, record, UpdateRoleBriefInput(title="Junior AI Engineer", seniority="mid",
            jd=record.jd, responsibilities=record.responsibilities, location=record.location,
            employment_type=record.employment_type, revision=record.revision), actor_id=q.user_id)
        vacancy, record = scope(q, db, vacancy_id, version_id)
        assert "configuration_changed" in service.problems(db, current, record, q.user_id)
        db.rollback()


def test_removing_all_documents_allows_brief_only_drafting(queue, monkeypatch):
    q = queue
    provider, vacancy_id, version_id = setup(q, monkeypatch)
    item = upload(q)
    with q.sessions() as db:
        listing = service.select(db, *scope(q, db, vacancy_id, version_id), item.doc, q.user_id)
        selection = listing["items"][0]["id"]
        listing = service.remove(db, *scope(q, db, vacancy_id, version_id), selection, q.user_id)
        assert listing["drafting"] == {**listing["drafting"], "inputs_ready": True, "mode": "brief_only"}
        vacancy, record = scope(q, db, vacancy_id, version_id)
        frozen = service.snapshot(db, vacancy, record, q.user_id)
        assert frozen.sources == [] and service.retrieve(db, frozen, record, q.user_id) == {"items": [], "context_tokens": 0}
        assert library.detail(db, item.doc, q.user_id)["id"] == item.doc  # removal never archives the document
    assert provider.calls == 0
