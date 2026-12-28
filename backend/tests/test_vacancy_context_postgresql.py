"""Knowledge Base drafting inputs over real pgvector indexes with synthetic embeddings; no provider calls."""
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from test_jobs_postgresql import queue  # noqa: F401
from test_admin_concurrency import isolated_admin_engine  # noqa: F401
from test_documents import docx
from test_library_postgresql import prepare, upload, worker
from app.core.security import password_hasher
from app.models import Role, User, UserRole, VacancyAssignment, VacancyKnowledgeDocument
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


def share(q, vacancy_id, document_id):
    """Put a library file in the vacancy's Knowledge Base."""
    with q.sessions() as db:
        row = VacancyKnowledgeDocument(vacancy_id=vacancy_id, document_id=document_id, added_by=q.user_id)
        db.add(row); db.commit()
        return row.id


def colleague(q, vacancy_id):
    """Another HR user assigned to the vacancy, who owns none of the files."""
    with q.sessions() as db:
        user = User(email="kb-colleague@example.com", password_hash=password_hasher.hash("test-only-password"))
        db.add(user); db.flush()
        db.add(UserRole(user_id=user.id, role_id=db.scalar(select(Role.id).where(Role.name == "hr"))))
        db.add(VacancyAssignment(user_id=user.id, vacancy_id=vacancy_id)); db.commit()
        return user.id


def test_ready_knowledge_base_files_are_frozen_and_searched_by_anyone_on_the_vacancy(queue, monkeypatch):
    q = queue
    provider, vacancy_id, version_id = setup(q, monkeypatch)
    shared, other = upload(q), upload(q, "context-other-001", docx(), "other.docx")
    share(q, vacancy_id, shared.doc)
    with q.sessions() as db:  # A file still being read is left out, never waited on by the backend.
        assert service.snapshot(db, *scope(q, db, vacancy_id, version_id), q.user_id).sources == []
        db.rollback()
    drain(q)
    ctx = SimpleNamespace(check=lambda: None, data_sessions=q.sessions)
    with q.sessions() as db:
        vacancy, record = scope(q, db, vacancy_id, version_id)
        frozen = service.snapshot(db, vacancy, record, q.user_id)
        assert frozen.shared and [s.document_id for s in frozen.sources] == [shared.doc]
        assert frozen.sources[0].version_id == shared.version and frozen.query.startswith("Role: Junior AI Engineer\nSeniority: junior")
        assert service.problems(db, frozen, record, q.user_id) == []
        result = service.retrieve(db, frozen, record, q.user_id, context=ctx)
        # Only the frozen Knowledge Base version is searched; the uploader's other file never appears.
        assert result["items"] and {i["version_id"] for i in result["items"]} == {shared.version}
        assert other.doc not in {i["document_id"] for i in result["items"]}
    # A colleague on the vacancy searches the shared file without owning it.
    mate = colleague(q, vacancy_id)
    with q.sessions() as db:
        record = scope(q, db, vacancy_id, version_id)[1]
        assert {i["version_id"] for i in service.retrieve(db, frozen, record, mate, context=ctx)["items"]} == {shared.version}
    assert provider.calls == 4  # two index batches plus two query embeddings


def test_changed_removed_and_edited_inputs_are_detected_before_use(queue, monkeypatch):
    q = queue
    _, vacancy_id, version_id = setup(q, monkeypatch)
    item = upload(q)
    entry = share(q, vacancy_id, item.doc)
    drain(q)
    with q.sessions() as db:
        frozen = service.snapshot(db, *scope(q, db, vacancy_id, version_id), q.user_id)
        db.rollback()
    added = upload(q, "context-added-001", docx(), "added.docx")
    share(q, vacancy_id, added.doc)
    drain(q)
    with q.sessions() as db:  # Adding another file does not make an earlier draft stale.
        assert service.problems(db, frozen, scope(q, db, vacancy_id, version_id)[1], q.user_id) == []
        db.rollback()
    replacement = upload(q, "context-replacement-001", docx(), "project.docx", item.doc)
    with q.sessions() as db:  # A newer version, still being read, is left out and the old one is no longer searchable.
        record = scope(q, db, vacancy_id, version_id)[1]
        assert service.problems(db, frozen, record, q.user_id) == ["source_unavailable"]
        with pytest.raises(service.ContextError):
            service.retrieve(db, frozen, record, q.user_id)
        db.rollback()
    drain(q)
    with q.sessions() as db:
        vacancy, record = scope(q, db, vacancy_id, version_id)
        assert service.problems(db, frozen, record, q.user_id) == ["source_changed"]
        current = service.snapshot(db, vacancy, record, q.user_id)
        assert [s.version_id for s in current.sources] == [replacement.version, added.version]
        db.rollback()
    with q.sessions() as db:  # Archiving a library file makes drafts that searched it stale.
        library.archive(db, added.doc, q.user_id)
    with q.sessions() as db:
        vacancy, record = scope(q, db, vacancy_id, version_id)
        assert service.problems(db, current, record, q.user_id) == ["source_unavailable"]
        current = service.snapshot(db, vacancy, record, q.user_id)
        assert [s.document_id for s in current.sources] == [item.doc]
        db.rollback()
    with q.sessions() as db:  # So does removing the file from the Knowledge Base.
        db.get(VacancyKnowledgeDocument, entry).deleted_at = datetime.now(UTC)
        db.commit()
        assert service.problems(db, current, scope(q, db, vacancy_id, version_id)[1], q.user_id) == ["source_unavailable"]
        db.rollback()
    with q.sessions() as db:  # Editing the brief makes any earlier drafting snapshot stale.
        vacancy, record = scope(q, db, vacancy_id, version_id)
        vacancies.save_brief(db, vacancy, record, UpdateRoleBriefInput(title="Junior AI Engineer", seniority="senior",
            jd=record.jd, responsibilities=record.responsibilities, location=record.location,
            employment_type=record.employment_type, revision=record.revision), actor_id=q.user_id)
        vacancy, record = scope(q, db, vacancy_id, version_id)
        assert "configuration_changed" in service.problems(db, current, record, q.user_id)
        db.rollback()


def test_no_knowledge_base_files_drafts_from_the_brief_alone_and_old_private_picks_are_stale(queue, monkeypatch):
    q = queue
    provider, vacancy_id, version_id = setup(q, monkeypatch)
    with q.sessions() as db:
        vacancy, record = scope(q, db, vacancy_id, version_id)
        frozen = service.snapshot(db, vacancy, record, q.user_id)
        assert frozen.sources == [] and service.retrieve(db, frozen, record, q.user_id) == {"items": [], "context_tokens": 0}
        # A job from before the Knowledge Base froze private picks; those are retired, so it is stale.
        legacy = frozen.model_copy(update={"shared": False, "sources": [
            service.FrozenSource(selection_id=1, document_id=1, version_id=1, index_job_id=1)]})
        assert service.problems(db, legacy, record, q.user_id) == ["selection_changed"]
    assert provider.calls == 0
