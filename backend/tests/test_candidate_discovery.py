"""Part 1 semantic retrieval with synthetic local models; never calls paid/live providers."""
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
import pytest
from pydantic import ValidationError
from sqlalchemy import select, func
from test_jobs_postgresql import queue  # noqa: F401
from test_admin_concurrency import isolated_admin_engine  # noqa: F401
from test_evidence_postgresql import prepare, submit, mock, claim, context
from test_evidence import output
from test_vacancies import brief, seed_scorecard
from app.crud import jobs as job_store, documents as document_store
from app.models import (User, Role, UserRole, Vacancy, VacancyAssignment, Application, Document,
    VacancyConfiguration, EvidenceExtraction, EvidenceSource, CandidateEvidence, ProcessingJob)
from app.models.candidate_discovery import CandidateEvidenceChunk, CandidateEvidenceIndex
from app.schemas.candidate_discovery import CandidatePreviewRequest, CandidateIndexSnapshot, IndexedFact
from app.schemas.vacancy import RoleBriefInput
from app.services import candidate_discovery as discovery, rag_providers, jobs, vacancies
from app.services.rag_providers import EmbeddingResponse
from app.services.document_processing import ProcessingError
from app.workers.process_jobs import Worker
from scripts.backfill_candidate_evidence import page
from app.models.library import LibraryModelCall
from fastapi.testclient import TestClient
from app.main import app
from app.core import security
from fastapi import HTTPException
from app.api.routes.candidate_discovery import call
from app.workers.handlers import TaskTimedOut


class Embedding:
    def __init__(self): self.seen = []
    def embed(self, texts, *, context):
        self.seen.extend(texts)
        return EmbeddingResponse(vectors=[[1., 0., 0.] for _ in texts], input_tokens=7, total_tokens=7)
    embed_query = embed


class Reranker:
    def __init__(self): self.seen = []
    def rank(self, query, passages, *, context):
        self.seen = passages
        return list(reversed(range(len(passages))))


def setup(q, monkeypatch):
    monkeypatch.setattr(discovery, "get_settings", lambda: q.settings)
    q.settings.embedding_provider = "synthetic"
    q.settings.embedding_model = "synthetic-three-dimensional"
    q.settings.embedding_dimensions = 3
    embedding, reranker = Embedding(), Reranker()
    monkeypatch.setattr(rag_providers, "embedding_provider", lambda _: embedding)
    monkeypatch.setattr(rag_providers, "reranking_provider", lambda _: reranker)
    return embedding, reranker


def target(q):
    with q.sessions() as db:
        item = vacancies.create(db, RoleBriefInput(**brief()), q.user_id)
        vid, cid = item["id"], item["versions"][0]["id"]
        seed_scorecard(db, vid, cid, q.user_id)
        config = db.get(VacancyConfiguration, cid)
        vacancies.approve(db, vacancies.scoped(db, vid, q.user_id), config, config.revision, q.user_id)
        return vid, CandidatePreviewRequest(configuration_id=cid)


def extract(q, monkeypatch):
    case = prepare(q, monkeypatch)
    identifier = submit(q, case)
    mock(monkeypatch, [output()])
    worker = Worker(sessions=q.sessions); worker.register()
    assert worker.tick()
    with q.sessions() as db:
        assert job_store.get(db, identifier).status == "succeeded"
        queued = db.scalar(select(ProcessingJob).where(ProcessingJob.task_type == "candidate.index"))
        assert queued is not None and queued.status == "queued"
        case.index_job = queued.id
        case.extraction = queued.payload["extraction_id"]
    return case, worker


def preview(q, vid, request):
    with q.sessions() as db:
        return discovery.retrieve(db, q.user_id, vid, request,
            context=SimpleNamespace(check=lambda: None, data_sessions=q.sessions))


def test_extraction_indexes_and_retrieval_is_separate_and_source_referenced(queue, monkeypatch):
    q = queue; embedding, reranker = setup(q, monkeypatch)
    case, worker = extract(q, monkeypatch)
    assert worker.tick()
    vid, request = target(q)
    result = preview(q, vid, request)
    assert len(result["items"]) == 1
    candidate = result["items"][0]
    assert candidate["person"] == f"user:{case.candidate}"
    evidence = candidate["evidence"][0]
    assert evidence["document_id"] == case.document and evidence["document_version"] == 1
    assert evidence["source_ids"] and evidence["fact_id"] and evidence["extraction_id"] == case.extraction
    assert "score" not in candidate and "category" not in candidate
    assert reranker.seen and "Python" in reranker.seen[0]
    with q.sessions() as db:
        assert db.scalar(select(func.count()).select_from(CandidateEvidenceIndex)) == 1
        # Stable backfill replay and cursor, no extraction/model calls performed by the command.
        calls = len(embedding.seen)
        # Already indexed with this profile, so the default run skips it.
        assert page(db, q.user_id, 0, 10, "test")["examined"] == 0
        first = page(db, q.user_id, 0, 1, "test", missing_only=False)
        second = page(db, q.user_id, 0, 1, "test", missing_only=False)
        assert first["queued"] == 1 and second["queued"] == 0
        assert first["next_after"] == case.extraction
        assert page(db, q.user_id, first["next_after"], 10, "test", missing_only=False)["examined"] == 0
        assert len(embedding.seen) == calls


def test_source_scope_revocation_excluded_and_archived_vacancies_kept(queue, monkeypatch):
    q = queue; setup(q, monkeypatch); case, worker = extract(q, monkeypatch); assert worker.tick()
    vid, request = target(q)
    with q.sessions() as db:
        assignment = db.scalar(select(VacancyAssignment).where(VacancyAssignment.user_id == q.user_id,
            VacancyAssignment.vacancy_id == case.vacancy))
        assignment.deleted_at = datetime.now(UTC); db.commit()
    assert preview(q, vid, request)["items"] == []
    with q.sessions() as db:
        with pytest.raises(jobs.JobError): discovery.binding(db, q.user_id, case.extraction)
        assignment = db.scalar(select(VacancyAssignment).where(VacancyAssignment.vacancy_id == case.vacancy)
            .execution_options(include_deleted=True))
        assignment.deleted_at = None
        db.get(Vacancy, case.vacancy).status = "archived"; db.commit()
    # Read resumes on archived vacancies stay in the talent pool, as on the Candidates page.
    assert len(preview(q, vid, request)["items"]) == 1


def test_new_resume_and_embedding_profile_exclude_obsolete_vectors(queue, monkeypatch):
    q = queue; setup(q, monkeypatch); case, worker = extract(q, monkeypatch); assert worker.tick()
    vid, request = target(q)
    q.settings.embedding_model = "changed-model"
    assert preview(q, vid, request)["items"] == []
    q.settings.embedding_model = "synthetic-three-dimensional"
    assert preview(q, vid, request)["items"]
    with q.sessions() as db:
        old = db.get(Document, case.document)
        document_store.add(db, case.app, case.config, case.candidate, "new.pdf", "pdf", "application/pdf",
            b"synthetic", {"text": "New version", "status": "extracted", "truncated": False})
        db.commit()
    assert preview(q, vid, request)["items"] == []


def test_stale_index_completion_and_invalid_vectors_do_not_publish(queue, monkeypatch):
    q = queue; setup(q, monkeypatch); case, _ = extract(q, monkeypatch)
    lease = claim(q, case.index_job)
    snapshot = CandidateIndexSnapshot.model_validate(lease.payload)
    data = discovery.process(context(q, lease), snapshot)
    data["vectors"] = [[1., 0.]]
    with q.sessions() as db:
        with pytest.raises(ProcessingError): jobs.complete(db, lease, data)
        db.rollback()
        assert db.scalar(select(func.count()).select_from(CandidateEvidenceIndex)) == 0
    data = discovery.process(context(q, lease), snapshot)
    with q.sessions() as db:
        document_store.add(db, case.app, case.config, case.candidate, "new.pdf", "pdf", "application/pdf",
            b"synthetic", {"text": "New version", "status": "extracted", "truncated": False})
        db.commit()
        assert jobs.complete(db, lease, data); db.commit()
        assert db.scalar(select(func.count()).select_from(CandidateEvidenceIndex)) == 0
        assert job_store.result(db, lease.job_id).data["status"] == "superseded"


def test_professional_allowlist_omits_contact_and_assessments(queue, monkeypatch):
    q = queue; setup(q, monkeypatch); case, _ = extract(q, monkeypatch)
    with q.sessions() as db:
        fact = CandidateEvidence(extraction_id=case.extraction, category="projects", ordinal=1,
            fields={"name": "Search", "description": "Built SQL tools; email: hidden@example.test; phone: +60 12 000 0000.",
                "disc": "dominant", "address": "secret", "technologies": ["Python"]},
            citations=[{"source_id": db.scalar(select(EvidenceSource.id)), "quote": "Python", "segment_key": "s000001"}])
        db.add(fact); db.commit()
        text = " ".join(p.text for p in discovery.fact_chunks(db, case.extraction))
        assert "Python" in text and "SQL" in text
        assert all(word not in text for word in ["hidden@", "345", "dominant", "secret", "disc"])


def row(chunk_id, person, extraction, distance, text=None, document=None):
    """A search row: (chunk, person, application_id, document_id, document_version, extraction_id, distance)."""
    return (SimpleNamespace(id=chunk_id, fact_id=chunk_id, source_ids=[1], text=text or f"fact {chunk_id}"),
        person, 100, document or extraction, 1, extraction, distance)


def test_search_plan_has_a_role_text_one_text_per_criterion_and_criteria_first_for_the_reranker(monkeypatch):
    criteria = [SimpleNamespace(name="Log Analysis", description="Reads SIEM logs", level="junior", weight=Decimal("25.00")),
        SimpleNamespace(name="Mentoring", description="Coaches analysts", level="senior", weight=Decimal("20.00"))]
    monkeypatch.setattr(discovery.store, "criteria", lambda db, config_id: criteria)
    config = SimpleNamespace(id=1, title="Security Analyst", seniority="junior", jd="Protect systems. " * 400,
        responsibilities="Monitor alerts.", levels=[{"level": "junior", "min_years": 0, "max_years": 3, "extra": 1}])
    search = discovery.plan(None, config, SimpleNamespace(candidate_query_tokens=128))
    assert search["truncated"] and "Log Analysis" not in search["texts"][0]
    assert search["texts"][1:] == ["Security Analyst: Log Analysis: Reads SIEM logs", "Security Analyst: Mentoring: Coaches analysts"]
    assert search["criteria"][0] == {"index": 1, "level": "junior", "weight": 25.0, "text": search["texts"][1]}
    assert search["levels"] == [{"level": "junior", "min_years": 0, "max_years": 3}]
    # The reranker query is short, so criteria come before the long description and are never cut off.
    assert search["rerank"].index("Mentoring") < search["rerank"].index("Protect systems") and len(search["rerank"]) <= 4000


def test_collect_keeps_each_vectors_best_fact_per_person(monkeypatch):
    results = {0: [row(1, "a", 10, 0.3), row(2, "b", 20, 0.5)], 1: [row(3, "a", 10, 0.1), row(1, "a", 10, 0.4)]}
    monkeypatch.setattr(discovery.store, "search", lambda db, actor, p, vector, *rest: results[vector[0]])
    settings = SimpleNamespace(candidate_retrieval_top_k=150, candidate_min_similarity=0.35, candidate_chunks_per_person=5)
    found = discovery.collect(None, 1, {}, [[0], [1]], settings, 9)
    assert found["a"]["best"] == {0: (pytest.approx(0.7), 1), 1: (pytest.approx(0.9), 3)}
    assert set(found["a"]["rows"]) == {1, 3} and set(found["b"]["best"]) == {0}


def test_search_score_weighs_criteria_by_scorecard_weight_plus_the_role_text():
    criteria = [{"index": 1, "level": None, "weight": 75.0}, {"index": 2, "level": None, "weight": 25.0}]
    assert discovery.weigh({1: (0.8, 1), 2: (0.4, 2), 0: (0.5, 3)}, criteria, 0.2) == pytest.approx(0.8 * (0.75 * 0.8 + 0.25 * 0.4) + 0.2 * 0.5)
    # The same similarity counts more on a heavier criterion; nothing above the gate counts as 0.
    assert discovery.weigh({1: (0.6, 1)}, criteria, 0.2) > discovery.weigh({2: (0.6, 2)}, criteria, 0.2)
    assert discovery.weigh({}, criteria, 0.2) == 0 and discovery.weigh({0: (0.5, 1)}, [], 0.2) == 0.5


def test_evidence_puts_the_heaviest_criterion_first_and_keeps_the_primary_resume():
    rows = {1: row(1, "a", 10, 0.2), 2: row(2, "a", 10, 0.3), 3: row(3, "a", 20, 0.4), 4: row(4, "a", 10, 0.1, text="FACT 1")}
    entry = {"best": {1: (0.6, 2), 2: (0.9, 1), 0: (0.5, 4)}, "rows": rows}
    criteria = [{"index": 1, "level": None, "weight": 75.0}, {"index": 2, "level": None, "weight": 25.0}]
    assert [part["chunk_id"] for part in discovery.evidence(entry, criteria, 2, 10)] == [2, 1]
    assert [part["chunk_id"] for part in discovery.evidence(entry, criteria, 5, 10)] == [2, 1, 3]  # FACT 1 repeats fact 1
    # Discovery scoring reads the primary (newest) resume, so one fact always comes from it.
    assert [part["chunk_id"] for part in discovery.evidence(entry, criteria, 2, 20)] == [2, 3]
    # When the newest resume repeats a chosen fact, that copy is used instead of a duplicate.
    rows[5] = row(5, "a", 20, 0.5, text="fact 2")
    assert [part["chunk_id"] for part in discovery.evidence(entry, criteria, 2, 20)] == [5, 1]


def test_fusion_blends_the_similarity_order_with_the_reranker_order():
    assert discovery.fuse(3, [0, 1, 2]) == [0, 1, 2]
    assert discovery.fuse(4, [3, 0, 1, 2]) == [0, 3, 1, 2]  # the reranker's favourite climbs, the top stays
    with pytest.raises(ValidationError): CandidatePreviewRequest(configuration_id=1, limit=11)


def test_shortlist_scores_people_on_the_criteria_of_the_level_their_years_place_them(monkeypatch):
    search = {"levels": [{"level": "junior", "min_years": 0, "max_years": 3}, {"level": "senior", "min_years": 3, "max_years": None}],
        "criteria": [{"index": 1, "level": "junior", "weight": 100.0}, {"index": 2, "level": "senior", "weight": 100.0}]}
    found = {"junior-fit": {"best": {1: (0.8, 1)}, "rows": {1: row(1, "junior-fit", 10, 0.2)}},
        "senior-only": {"best": {2: (0.9, 2)}, "rows": {2: row(2, "senior-only", 20, 0.1)}},
        "senior-fit": {"best": {2: (0.7, 3)}, "rows": {3: row(3, "senior-fit", 30, 0.3)}}}
    levels = {10: "junior", 20: "junior", 30: "senior"}
    monkeypatch.setattr(discovery, "place", lambda db, extraction, bands: levels[extraction])
    settings = SimpleNamespace(candidate_context_weight=0.0, candidate_chunks_per_person=5, candidate_rerank_pool=30)
    # senior-only matches only senior criteria but is placed junior, so nothing they are scored on matches.
    assert [item["person"] for item in discovery.shortlist(None, found, search, settings)] == ["junior-fit", "senior-fit"]
    settings.candidate_rerank_pool = 1
    assert [item["person"] for item in discovery.shortlist(None, found, search, settings)] == ["junior-fit"]


def test_candidate_and_unassigned_staff_cannot_resolve_target(queue, monkeypatch):
    q = queue; setup(q, monkeypatch); case, worker = extract(q, monkeypatch); assert worker.tick()
    vid, request = target(q)
    with q.sessions() as db:
        with pytest.raises(jobs.JobError) as error: discovery.target(db, case.candidate, vid, request.configuration_id)
        assert error.value.status == 403
        db.add(UserRole(user_id=case.candidate, role_id=db.scalar(select(Role.id).where(Role.name == "hr")))); db.commit()
        with pytest.raises(jobs.JobError) as error: discovery.target(db, case.candidate, vid, request.configuration_id)
        assert error.value.status == 404


def seed_historical(q, case, count, emails=None):
    """count portal applicants with read, indexed resumes; with emails, resumes staff uploaded instead (one per
    email, no account) and their application ids are returned. The last one is never similar enough."""
    identifiers = []
    with q.sessions() as db:
        for number in range(len(emails) if emails else count):
            candidate = None if emails else User(email=f"historical-{number}@example.test", password_hash="unused")
            if candidate is not None: db.add(candidate); db.flush()
            application = (Application(candidate_user_id=None, vacancy_id=case.vacancy, external_name=f"Uploaded {number}",
                external_email=emails[number]) if emails else Application(candidate_user_id=candidate.id, vacancy_id=case.vacancy))
            db.add(application); db.flush()
            doc = document_store.add(db, application.id, case.config, candidate.id if candidate else q.user_id, "resume.pdf", "pdf",
                "application/pdf", b"synthetic", {"text": "Python", "status": "extracted", "truncated": False})
            def job(task):
                row, _ = job_store.insert_once(db, {"requested_by_id": q.user_id, "vacancy_id": case.vacancy,
                    "application_id": application.id, "task_type": task, "payload": {}, "payload_hash": "f"*64,
                    "idempotency_hash": jobs.digest(f"synthetic-{number}-{task}"), "max_attempts": 2,
                    "status": "succeeded", "attempts": 0, "available_at": job_store.clock(db)})
                return row
            extraction = EvidenceExtraction(job_id=job("resume.extract").id, document_id=doc.id,
                document_version=doc.version, parser_version="source-parser-v1", provider="synthetic",
                model="synthetic", superseded_at_completion=False)
            db.add(extraction); db.flush()
            source = EvidenceSource(extraction_id=extraction.id, segment_key="s000001", location="pdf/page/1",
                page=1, method="parser", text="Python developer")
            db.add(source); db.flush()
            fact = CandidateEvidence(extraction_id=extraction.id, category="skills", ordinal=1,
                fields={"name": "Python"}, citations=[{"source_id": source.id, "segment_key": "s000001", "quote": "Python"}])
            db.add(fact); db.flush()
            discovery.store.create_index(db, extraction.id, job("candidate.index").id, discovery.profile(q.settings),
                [IndexedFact(fact_id=fact.id, source_ids=[source.id], text="skills: name: Python")],
                [[0., 1., 0.]] if number == (len(emails) if emails else count)-1 else [[1., 0., 0.]])
            identifiers.append(application.id if emails else candidate.id)
        db.commit()
    return identifiers


def test_real_pg_retrieval_reranks_people_and_returns_at_most_ten(queue, monkeypatch):
    q = queue; _, reranker = setup(q, monkeypatch)
    case, worker = extract(q, monkeypatch); assert worker.tick()
    people = seed_historical(q, case, 12)
    vid, request = target(q)
    result = preview(q, vid, request)
    assert result["reranked_candidates"] == 12  # original plus 11 relevant historical people
    assert len(result["items"]) == 10 and len(reranker.seen) == 12
    assert len({item["person"] for item in result["items"]}) == 10
    assert f"user:{people[-1]}" not in {item["person"] for item in result["items"]}  # low similarity excluded
    assert len(preview(q, vid, CandidatePreviewRequest(configuration_id=request.configuration_id, limit=2))["items"]) == 2


def test_retrieval_refuses_invalid_reranker_order_and_revocation_during_call(queue, monkeypatch):
    q = queue; _, reranker = setup(q, monkeypatch)
    case, worker = extract(q, monkeypatch); assert worker.tick()
    vid, request = target(q)
    monkeypatch.setattr(reranker, "rank", lambda *args, **kw: [True])
    with pytest.raises(ProcessingError): preview(q, vid, request)
    def revoke(*args, **kwargs):
        with q.sessions() as db:
            row = db.scalar(select(VacancyAssignment).where(VacancyAssignment.vacancy_id == case.vacancy,
                VacancyAssignment.user_id == q.user_id))
            row.deleted_at = datetime.now(UTC); db.commit()
        return [0]
    monkeypatch.setattr(reranker, "rank", revoke)
    with pytest.raises(jobs.JobError): preview(q, vid, request)


def test_index_crash_rollback_retry_and_accounting(queue, monkeypatch):
    q = queue; setup(q, monkeypatch); case, _ = extract(q, monkeypatch)
    q.settings.worker_lease_seconds = 30
    lease = claim(q, case.index_job)
    data = discovery.process(context(q, lease), CandidateIndexSnapshot.model_validate(lease.payload))
    with q.sessions() as db:
        assert jobs.complete(db, lease, data); db.rollback()
        assert db.scalar(select(func.count()).select_from(CandidateEvidenceIndex)) == 0
        job = job_store.get(db, lease.job_id)
        job.lease_expires_at = job_store.clock(db) - timedelta(seconds=1); db.commit()
        assert not jobs.complete(db, lease, data)
        jobs.recover(db); job.available_at = job_store.clock(db) - timedelta(seconds=1); db.commit()
    retry = claim(q, case.index_job)
    data = discovery.process(context(q, retry), CandidateIndexSnapshot.model_validate(retry.payload))
    with q.sessions() as db:
        assert jobs.complete(db, retry, data); db.commit()
        assert not jobs.complete(db, retry, data)
        assert db.scalar(select(func.count()).select_from(CandidateEvidenceIndex)) == 1
        calls = list(db.scalars(select(LibraryModelCall).where(LibraryModelCall.job_id == case.index_job)))
        assert len(calls) == 2 and all(call.purpose == "candidate_index" and call.total_tokens == 7 for call in calls)


def test_preview_api_csrf_candidate_isolation_and_safe_validation(queue, monkeypatch):
    q = queue; setup(q, monkeypatch)
    # isolated_admin_engine already installs authentication and DB overrides using the same schema.
    with q.sessions() as db:
        user = db.get(User, q.user_id)
        user.password_hash = security.password_hasher.hash("synthetic-test-password")
        db.commit()
    with TestClient(app) as client:
        origin = {"Origin": "http://localhost:3012"}
        assert client.post("/auth/login", headers=origin,
            json={"email": "queue@example.com", "password": "synthetic-test-password"}).status_code == 200
        url = f"/staff/vacancies/{q.vacancy_id}/candidate-discovery/retrieval-preview"
        assert client.post(url, headers=origin, json={"configuration_id": 1}).status_code == 403
        token = client.get("/auth/csrf").json()["csrf_token"]
        response = client.post(url, headers={**origin, "X-CSRF-Token": token},
            json={"configuration_id": 1, "limit": 11})
        assert response.status_code == 422 and response.json() == {"detail": "Invalid request data"}
        response = client.post("/staff/candidate-evidence/999999/index-jobs",
            headers={**origin, "X-CSRF-Token": token, "Idempotency-Key": "synthetic-index-request"})
        assert response.status_code == 404


def test_dimension_change_is_safe_and_index_history_is_immutable(queue, monkeypatch):
    q = queue; embedding, _ = setup(q, monkeypatch)
    case, worker = extract(q, monkeypatch); assert worker.tick()
    vid, request = target(q)
    q.settings.embedding_dimensions = 4
    monkeypatch.setattr(embedding, "embed_query", lambda texts, **kw: EmbeddingResponse(vectors=[[1., 0., 0., 0.]]))
    assert preview(q, vid, request)["items"] == []
    with q.sessions() as db:
        index = db.scalar(select(CandidateEvidenceIndex))
        index.profile = {"model": "changed"}
        with pytest.raises(ValueError): db.flush()
        db.rollback()


def test_latest_extraction_replaces_previous_retrieval_only_when_index_ready(queue, monkeypatch):
    q = queue; setup(q, monkeypatch); case, worker = extract(q, monkeypatch); assert worker.tick()
    vid, request = target(q)
    assert preview(q, vid, request)["items"]
    identifier = submit(q, case, "second-successful-extraction")
    mock(monkeypatch, [output()]); assert worker.tick()
    with q.sessions() as db:
        assert job_store.get(db, identifier).status == "succeeded"
    assert preview(q, vid, request)["items"] == []  # old extraction cannot fill the current-index gap
    assert worker.tick()
    found = preview(q, vid, request)["items"][0]["evidence"][0]
    assert found["extraction_id"] != case.extraction


@pytest.mark.parametrize("kind", ["application", "user", "assignment"])
def test_archived_source_records_and_disabled_candidates_are_never_searched(queue, monkeypatch, kind):
    q = queue; setup(q, monkeypatch); case, worker = extract(q, monkeypatch); assert worker.tick()
    vid, request = target(q)
    with q.sessions() as db:
        if kind == "application": db.get(Application, case.app).deleted_at = datetime.now(UTC)
        elif kind == "user": db.get(User, case.candidate).is_active = False
        else:
            db.scalar(select(VacancyAssignment).where(VacancyAssignment.user_id == q.user_id,
                VacancyAssignment.vacancy_id == case.vacancy)).deleted_at = datetime.now(UTC)
        db.commit()
    assert preview(q, vid, request)["items"] == []


def test_per_person_cap_precedes_global_chunk_limit(queue, monkeypatch):
    q = queue; setup(q, monkeypatch); case, worker = extract(q, monkeypatch); assert worker.tick()
    people = seed_historical(q, case, 4)
    # Publish another immutable index of the same current extraction containing many distinct pieces.
    # It wins over the earlier index for this extraction/profile, but cannot crowd out other people.
    with q.sessions() as db:
        queued = discovery.enqueue(db, q.user_id, case.extraction, "synthetic-long-evidence-index", commit=True)
        facts = []
        source_id = db.scalar(select(EvidenceSource.id).where(EvidenceSource.extraction_id == case.extraction))
        for ordinal in range(1, 21):
            fact = CandidateEvidence(extraction_id=case.extraction, category="projects", ordinal=ordinal,
                fields={"name": f"Project {ordinal}"}, citations=[{"source_id": source_id}])
            db.add(fact); db.flush()
            facts.append(IndexedFact(fact_id=fact.id, source_ids=[source_id], text=f"Project {ordinal}"))
        discovery.store.create_index(db, case.extraction, queued["id"], discovery.profile(q.settings),
            facts, [[1., 0., 0.] for _ in facts]); db.commit()
    q.settings.candidate_retrieval_top_k = 5
    q.settings.candidate_chunks_per_person = 2
    vid, request = target(q)
    result = preview(q, vid, request)
    assert len(result["items"]) == 4 and all(len(person["evidence"]) <= 2 for person in result["items"])


def test_candidate_session_cannot_call_discovery_api(queue, monkeypatch):
    q = queue; setup(q, monkeypatch)
    with q.sessions() as db:
        user = User(email="discovery-candidate@example.com", password_hash=security.password_hasher.hash("synthetic-test-password"))
        db.add(user); db.flush()
        db.add(UserRole(user_id=user.id, role_id=db.scalar(select(Role.id).where(Role.name == "candidate")))); db.commit()
    with TestClient(app) as client:
        origin = {"Origin": "http://localhost:3012"}
        assert client.post("/auth/login", headers=origin,
            json={"email": "discovery-candidate@example.com", "password": "synthetic-test-password"}).status_code == 200
        token = client.get("/auth/csrf").json()["csrf_token"]
        assert client.post(f"/staff/vacancies/{q.vacancy_id}/candidate-discovery/retrieval-preview",
            headers={**origin, "X-CSRF-Token": token}, json={"configuration_id": 1}).status_code == 403


def test_model_deadline_has_a_safe_api_error():
    def timed_out():
        raise TaskTimedOut()
    with pytest.raises(HTTPException) as error:
        call(timed_out)
    assert error.value.status_code == 502
    assert error.value.detail == "Candidate retrieval/indexing model processing failed"


def test_uploaded_resumes_join_the_pool_as_one_person_per_email(queue, monkeypatch):
    q = queue; setup(q, monkeypatch)
    case, worker = extract(q, monkeypatch); assert worker.tick()
    uploads = seed_historical(q, case, 0, emails=["Shared@example.test", "shared@example.test", None, "never@example.test"])
    vid, request = target(q)
    people = [item["person"] for item in preview(q, vid, request)["items"]]
    # Two uploads with the same email (any case) are one person; an upload without one stands alone.
    assert people.count("email:shared@example.test") == 1 and f"app:{uploads[2]}" in people
    assert "email:never@example.test" not in people  # not similar enough
    with q.sessions() as db:
        source = discovery.store.binding(db, q.user_id, preview(q, vid, request)["items"][0]["evidence"][0]["extraction_id"])
        assert source["person"] in people


def test_people_already_in_the_target_vacancy_are_left_out(queue, monkeypatch):
    q = queue; setup(q, monkeypatch)
    case, worker = extract(q, monkeypatch); assert worker.tick()
    seed_historical(q, case, 0, emails=["shared@example.test", "other@example.test", "never@example.test"])
    vid, request = target(q)
    with q.sessions() as db:
        # The same person (same resume email) was already uploaded to the vacancy being matched.
        db.add(Application(candidate_user_id=None, vacancy_id=vid, external_name="Shared", external_email="SHARED@example.test"))
        db.commit()
    people = [item["person"] for item in preview(q, vid, request)["items"]]
    assert "email:shared@example.test" not in people and "email:other@example.test" in people


def test_indexing_is_offered_only_to_staff_on_the_resume_vacancy(queue, monkeypatch):
    q = queue; setup(q, monkeypatch)
    case, worker = extract(q, monkeypatch)
    with q.sessions() as db:
        assert discovery.indexable(db, q.user_id, case.extraction)
        assert not discovery.indexable(db, case.candidate, case.extraction)


def test_resumes_on_archived_vacancies_can_still_be_indexed(queue, monkeypatch):
    q = queue; setup(q, monkeypatch); case, worker = extract(q, monkeypatch)
    with q.sessions() as db:
        db.get(Vacancy, case.vacancy).status = "archived"; db.commit()
    assert worker.tick()
    with q.sessions() as db:
        assert job_store.get(db, case.index_job).status == "succeeded"
        assert discovery.store.pool_size(db, q.user_id, discovery.profile(q.settings)) == 1
