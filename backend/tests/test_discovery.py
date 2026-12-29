"""Real PostgreSQL discovery workflow with synthetic retrieval/model calls only."""
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
import json
from types import SimpleNamespace
import pytest
from sqlalchemy import func, select
from test_jobs_postgresql import queue  # noqa: F401
from test_admin_concurrency import isolated_admin_engine  # noqa: F401
from test_candidate_discovery import setup as models, extract, target, seed_historical
from test_evidence_postgresql import mock, claim, context
from app.crud import jobs as job_store, documents
from app.models import (Application, ScreeningResult, VacancyAssignment, User, UserRole, Role, Document,
    ProcessingJob, LLMCall, VacancyConfiguration)
from app.models.discovery import CandidateDiscoveryRun, CandidateDiscoveryResult
from app.schemas.discovery import DiscoveryTask, DiscoveryRetrievalResult
from app.schemas.matching import MatchingSnapshot
from app.services import discovery, jobs, vacancies
from app.agents.model_client import ProviderError
from app.workers.process_jobs import Worker
from fastapi.testclient import TestClient
from app.main import app
from test_vacancies import seed_scorecard
from app.agents import model_client
from app.models import CandidateEvidence, EvidenceSource
from sqlalchemy.exc import IntegrityError


def prepare(q, monkeypatch):
    monkeypatch.setattr(discovery, "get_settings", lambda: q.settings)
    q.settings.candidate_discovery_enabled = False
    embedding, reranker = models(q, monkeypatch)
    case, worker = extract(q, monkeypatch); assert worker.tick()
    q.settings.candidate_discovery_enabled = True
    vid, request = target(q)
    with q.sessions() as db:
        # Approval starts nothing; staff start the search.
        assert db.scalar(select(CandidateDiscoveryRun).where(CandidateDiscoveryRun.configuration_id == request.configuration_id)) is None
        rid = discovery.enqueue(db, q.user_id, vid, request.configuration_id, "staff-start")["id"]
        assert db.get(CandidateDiscoveryRun, rid).trigger == "refresh"
    return SimpleNamespace(case=case, worker=worker, vid=vid, cid=request.configuration_id, rid=rid)


def matching_response(snapshot, rating=3):
    fact = snapshot.evidence[0]; source = snapshot.sources[0]
    return {"criteria": [{"criterion_id": c.criterion_id, "state": "assessed", "rating": rating,
        "explanation": "**Demonstrated work** supports this approved anchor." if rating else "No supporting evidence found.",
        "citations": [{"evidence_id": fact.evidence_id, "source_id": source.source_id, "quote": source.text}] if rating else []}
        for c in snapshot.criteria]}


def rate(q, case, monkeypatch, rating=3):
    with q.sessions() as db:
        result = discovery.store.results(db, case.rid)[0]
        snapshot = MatchingSnapshot.model_validate(result.snapshot["matching"])
    mock(monkeypatch, [matching_response(snapshot, rating)])
    assert case.worker.tick()


def test_approval_graph_evaluation_scores_history_and_no_screening_writes(queue, monkeypatch):
    q = queue; case = prepare(q, monkeypatch)
    with q.sessions() as db:
        applications = db.scalar(select(func.count()).select_from(Application))
        assert db.scalar(select(func.count()).select_from(CandidateDiscoveryRun)) == 1
    assert case.worker.tick()  # Part 1 retrieval, frozen rows, dispatch evaluation
    rate(q, case, monkeypatch)
    with q.sessions() as db:
        result = discovery.detail(db, q.user_id, case.vid, case.rid)
        assert result["candidate_limit"] == 5
        assert result["status"] == "ready" and result["progress"] == {"total": 1, "completed": 1, "succeeded": 1, "failed": 0, "unavailable": 0}
        row = result["items"][0]
        assert row["category"] == "strong_potential" and row["data"]["calculation"]["final_total"] == "75.00"
        assert "**" in row["data"]["summary"] and row["data"]["citations"] and not row["stale"]
        assert db.scalar(select(func.count()).select_from(Application)) == applications
        assert db.scalar(select(func.count()).select_from(ScreeningResult)) == 0
        calls = list(db.scalars(select(LLMCall)))
        assert len(calls) == 2  # extraction + one discovery matching request
        call = next(c for c in calls if c.agent_name == "candidate_discovery")
        assert call.total_tokens == 125 and call.status == "completed"
        count = db.scalar(select(func.count()).select_from(ProcessingJob))
        discovery.listing(db, q.user_id, case.vid, case.cid)
        discovery.detail(db, q.user_id, case.vid, case.rid)
        assert db.scalar(select(func.count()).select_from(ProcessingJob)) == count


@pytest.mark.parametrize("rating,category", [(0, "limited_fit"), (1, "limited_fit"), (2, "potential_fit"), (4, "strong_potential")])
def test_transparent_decimal_categories(queue, monkeypatch, rating, category):
    q = queue; case = prepare(q, monkeypatch); assert case.worker.tick(); rate(q, case, monkeypatch, rating)
    with q.sessions() as db:
        result = discovery.detail(db, q.user_id, case.vid, case.rid)["items"][0]
        assert result["category"] == category
        assert result["data"]["calculation"]["earned_points"] == f"{rating*25:.2f}"
        assert result["data"]["calculation"]["unresolved_weight"] == "0.00"
        assert bool(result["data"]["gaps"]) == (rating <= 1)


def test_hard_cap_five_unique_candidates_before_ai_evaluation(queue, monkeypatch):
    q = queue; case = prepare(q, monkeypatch)
    seed_historical(q, case.case, 12)
    assert case.worker.tick()
    with q.sessions() as db:
        rows = discovery.store.results(db, case.rid)
        assert len(rows) == 5 and len({r.person_key for r in rows}) == 5
        assert db.scalar(select(func.count()).select_from(ProcessingJob).where(ProcessingJob.task_type == "discovery.evaluate")) == 5
    with pytest.raises(ValueError): DiscoveryRetrievalResult(run_id=1, candidates=[{
        "candidate_id": i+1, "application_id": 1, "document_id": 1, "extraction_id": 1,
        "failure_code": "source_unavailable"} for i in range(6)])


def test_refresh_idempotency_concurrency_and_active_run_guard(queue, monkeypatch):
    q = queue; case = prepare(q, monkeypatch)
    with q.sessions() as db:
        with pytest.raises(jobs.JobError) as error: discovery.enqueue(db, q.user_id, case.vid, case.cid, "another-active-run")
        assert error.value.status == 409
    assert case.worker.tick(); rate(q, case, monkeypatch)
    def refresh(_):
        with q.sessions() as db:
            return discovery.enqueue(db, q.user_id, case.vid, case.cid, "same-refresh-key")
    with ThreadPoolExecutor(max_workers=3) as pool: results = list(pool.map(refresh, range(3)))
    assert len({r["id"] for r in results}) == 1
    assert sum(not r["replayed"] for r in results) == 1
    assert results[0]["id"] != case.rid


def test_failed_evaluation_is_separate_and_refresh_starts_new_run(queue, monkeypatch):
    q = queue; case = prepare(q, monkeypatch); assert case.worker.tick()
    mock(monkeypatch, [{}]); assert case.worker.tick()
    with q.sessions() as db:
        result = discovery.detail(db, q.user_id, case.vid, case.rid)
        assert result["status"] == "ready" and result["items"][0]["status"] == "failed"
        assert result["items"][0]["category"] is None and result["items"][0]["data"] is None
        assert result["items"][0]["failure_code"] == "invalid_model_output"
        assert len(discovery.listing(db, q.user_id, case.vid, case.cid)["items"]) == 1
        assert discovery.enqueue(db, q.user_id, case.vid, case.cid, "intentional-refresh")["id"] != case.rid


def test_source_change_before_call_is_unavailable_and_old_results_are_stale(queue, monkeypatch):
    q = queue; case = prepare(q, monkeypatch); assert case.worker.tick()
    with q.sessions() as db:
        documents.add(db, case.case.app, case.case.config, case.case.candidate, "new.pdf", "pdf", "application/pdf",
            b"synthetic", {"text": "New source", "status": "extracted", "truncated": False}); db.commit()
    assert case.worker.tick()  # no LLM call against obsolete inputs
    with q.sessions() as db:
        view = discovery.detail(db, q.user_id, case.vid, case.rid)
        assert view["items"][0]["status"] == "unavailable" and view["items"][0]["stale"]
        assert view["items"][0]["category"] is None
        assert db.scalar(select(func.count()).select_from(LLMCall).where(LLMCall.agent_name == "candidate_discovery")) == 0


def test_source_revocation_hides_results_and_target_access_does_not_expand_pool(queue, monkeypatch):
    q = queue; case = prepare(q, monkeypatch); assert case.worker.tick(); rate(q, case, monkeypatch)
    with q.sessions() as db:
        row = db.scalar(select(VacancyAssignment).where(VacancyAssignment.user_id == q.user_id,
            VacancyAssignment.vacancy_id == case.case.vacancy))
        row.deleted_at = datetime.now(UTC); db.commit()
        assert discovery.detail(db, q.user_id, case.vid, case.rid)["items"] == []
        with pytest.raises(jobs.JobError): discovery.detail(db, case.case.candidate, case.vid, case.rid)
        other = User(email="other-staff@example.com", password_hash="unused")
        db.add(other); db.flush()
        db.add(UserRole(user_id=other.id, role_id=db.scalar(select(Role.id).where(Role.name == "hr"))))
        db.add(VacancyAssignment(user_id=other.id, vacancy_id=case.vid)); db.commit()
        # Runs are shared by the staff on the vacancy, but only people from vacancies a viewer is on are shown.
        assert case.rid in [run["id"] for run in discovery.listing(db, other.id, case.vid, case.cid)["items"]]
        assert discovery.detail(db, other.id, case.vid, case.rid)["items"] == []


def test_evaluation_retry_lease_fencing_and_no_duplicate_result(queue, monkeypatch):
    q = queue; case = prepare(q, monkeypatch); assert case.worker.tick()
    q.settings.worker_lease_seconds = 30
    with q.sessions() as db:
        result = discovery.store.results(db, case.rid)[0]; jobid = result.job_id
        snapshot = MatchingSnapshot.model_validate(result.snapshot["matching"])
    lease = claim(q, jobid)
    mock(monkeypatch, [matching_response(snapshot)])
    data = discovery.evaluate_process(context(q, lease), DiscoveryTask.model_validate(lease.payload))
    with q.sessions() as db:
        assert jobs.complete(db, lease, data); db.rollback()
        assert discovery.store.result(db, result.id).status == "pending"
        job = job_store.get(db, jobid); job.lease_expires_at = job_store.clock(db)-timedelta(seconds=1); db.commit()
        assert not jobs.complete(db, lease, data)
        jobs.recover(db); job.available_at = job_store.clock(db)-timedelta(seconds=1); db.commit()
    retry = claim(q, jobid)
    mock(monkeypatch, [matching_response(snapshot)])
    data = discovery.evaluate_process(context(q, retry), DiscoveryTask.model_validate(retry.payload))
    with q.sessions() as db:
        assert jobs.complete(db, retry, data); db.commit()
        assert not jobs.complete(db, retry, data)
        assert db.scalar(select(func.count()).select_from(CandidateDiscoveryResult)) == 1
        assert db.get(CandidateDiscoveryRun, case.rid).status == "ready"
        assert db.scalar(select(func.count()).select_from(LLMCall).where(LLMCall.job_id == jobid)) == 2


def test_scoped_apis_csrf_reload_and_category_filter(queue, monkeypatch):
    q = queue; case = prepare(q, monkeypatch); assert case.worker.tick(); rate(q, case, monkeypatch)
    with TestClient(app) as client:
        origin = {"Origin": "http://localhost:3012"}
        assert client.post("/auth/login", headers=origin,
            json={"email": "queue@example.com", "password": "test-only-password"}).status_code == 200
        token = client.get("/auth/csrf").json()["csrf_token"]
        base = f"/staff/vacancies/{case.vid}/discovery-runs"
        body = {"configuration_id": case.cid}
        assert client.post(base, headers=origin, json=body).status_code == 403
        history = client.get(base, params=body)
        assert history.status_code == 200 and len(history.json()["items"]) == 1
        detail = client.get(f"{base}/{case.rid}")
        assert detail.status_code == 200 and detail.headers["Cache-Control"] == "no-store"
        assert detail.json()["items"][0]["attachments"][0]["kind"] == "resume"
        assert client.get(f"{base}/{case.rid}?category=limited_fit").json()["items"] == []
        response = client.post(base, headers={**origin, "X-CSRF-Token": token, "Idempotency-Key": "api-refresh-once"}, json=body)
        assert response.status_code == 202
        replay = client.post(base, headers={**origin, "X-CSRF-Token": token, "Idempotency-Key": "api-refresh-once"}, json=body)
        assert replay.json()["id"] == response.json()["id"] and replay.json()["replayed"]


def test_retrieval_failure_releases_active_run_and_failed_stage_is_not_retried_by_reload(queue, monkeypatch):
    q = queue; case = prepare(q, monkeypatch)
    def failed(*args, **kwargs): raise ProviderError("provider_request")
    monkeypatch.setattr(discovery.retrieval, "retrieve", failed)
    assert case.worker.tick()
    with q.sessions() as db:
        result = discovery.detail(db, q.user_id, case.vid, case.rid)
        assert result["status"] == "failed" and result["failure_code"] == "provider_request"
        assert not result["items"]
        assert discovery.store.active(db, case.cid) is None
        assert discovery.enqueue(db, q.user_id, case.vid, case.cid, "retry-retrieval-explicit")["id"] != case.rid


def test_exhausted_transient_evaluation_has_two_accounted_calls_and_no_fit_label(queue, monkeypatch):
    q = queue; case = prepare(q, monkeypatch); assert case.worker.tick()
    mock(monkeypatch, [ProviderError("provider_temporary", retry=True), ProviderError("provider_temporary", retry=True)])
    assert case.worker.tick()
    with q.sessions() as db:
        result = discovery.store.results(db, case.rid)[0]
        job = job_store.get(db, result.job_id)
        assert job.status == "queued" and job.attempts == 1 and result.status == "pending"
        job.available_at = job_store.clock(db) - timedelta(seconds=1); db.commit()
    assert case.worker.tick()
    with q.sessions() as db:
        result = discovery.store.results(db, case.rid)[0]
        assert result.status == "failed" and result.category is None
        assert db.get(CandidateDiscoveryRun, case.rid).status == "ready"
        calls = list(db.scalars(select(LLMCall).where(LLMCall.job_id == result.job_id)))
        assert len(calls) == 2 and [c.attempt for c in calls] == [1, 2]


def test_new_approved_configuration_marks_previous_run_stale_and_starts_nothing(queue, monkeypatch):
    q = queue; case = prepare(q, monkeypatch); assert case.worker.tick(); rate(q, case, monkeypatch)
    with q.sessions() as db:
        vacancy = vacancies.scoped(db, case.vid, q.user_id, lock=True)
        new = vacancies.start_draft(db, vacancy, q.user_id)
        seed_scorecard(db, vacancy.id, new.id, q.user_id)
        vacancies.approve(db, vacancy, new, new.revision, q.user_id)
        assert discovery.detail(db, q.user_id, case.vid, case.rid)["stale"]
        assert discovery.detail(db, q.user_id, case.vid, case.rid)["items"][0]["stale"]
        assert len(list(db.scalars(select(CandidateDiscoveryRun)))) == 1
        with pytest.raises(jobs.JobError): discovery.enqueue(db, q.user_id, case.vid, case.cid, "stale-target-refresh")
        assert discovery.enqueue(db, q.user_id, case.vid, new.id, "new-version-refresh")["replayed"] is False


def test_source_change_during_provider_call_disallows_publishing_fresh_score(queue, monkeypatch):
    q = queue; case = prepare(q, monkeypatch); assert case.worker.tick()
    with q.sessions() as db:
        frozen = discovery.store.results(db, case.rid)[0]
        snapshot = MatchingSnapshot.model_validate(frozen.snapshot["matching"])
    def changed(self, request, messages, ctx):
        ctx.record_response({"id": "synthetic-call", "model": request.model, "usage": {"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10}})
        with q.sessions() as db:
            documents.add(db, case.case.app, case.case.config, case.case.candidate, "new.pdf", "pdf", "application/pdf",
                b"synthetic", {"text": "Changed", "status": "extracted", "truncated": False}); db.commit()
        return json.dumps(matching_response(snapshot))
    monkeypatch.setattr(model_client.AlibabaProvider, "generate", changed)
    assert case.worker.tick()
    with q.sessions() as db:
        result = discovery.store.results(db, case.rid)[0]
        assert result.status == "unavailable" and result.data is None
        assert db.scalar(select(LLMCall.total_tokens).where(LLMCall.job_id == result.job_id)) == 10


def test_tampered_frozen_scorecard_rejected_atomically(queue, monkeypatch):
    q = queue; case = prepare(q, monkeypatch)
    with q.sessions() as db: job_id = db.get(CandidateDiscoveryRun, case.rid).retrieval_job_id
    lease = claim(q, job_id)
    data = discovery.retrieve_process(context(q, lease), DiscoveryTask.model_validate(lease.payload))
    data["candidates"][0]["matching"]["criteria"][0]["description"] = "Forged target anchor context"
    with q.sessions() as db:
        with pytest.raises(ValueError): jobs.complete(db, lease, data)
        db.rollback()
        assert not discovery.store.results(db, case.rid)


def test_saved_results_sort_by_fresh_decimal_score_descending(queue, monkeypatch):
    q = queue; case = prepare(q, monkeypatch); seed_historical(q, case.case, 3)
    assert case.worker.tick()
    with q.sessions() as db: rows = discovery.store.results(db, case.rid)
    for index, row in enumerate(rows):
        snapshot = MatchingSnapshot.model_validate(row.snapshot["matching"])
        mock(monkeypatch, [matching_response(snapshot, [1, 4, 2][index])]); assert case.worker.tick()
    with q.sessions() as db:
        data = discovery.detail(db, q.user_id, case.vid, case.rid)
        assert [item["data"]["calculation"]["final_total"] for item in data["items"]] == ["100.00", "50.00", "25.00"]


def test_empty_retrieval_completes_without_paid_evaluation(queue, monkeypatch):
    q = queue; case = prepare(q, monkeypatch)
    monkeypatch.setattr(discovery.retrieval, "retrieve", lambda *args, **kwargs: {"items": []})
    assert case.worker.tick()
    with q.sessions() as db:
        assert db.get(CandidateDiscoveryRun, case.rid).status == "ready"
        assert not discovery.store.results(db, case.rid)
        assert db.scalar(select(func.count()).select_from(ProcessingJob).where(ProcessingJob.task_type == "discovery.evaluate")) == 0


def test_discovery_disabled_never_queues_new_approval_or_refresh(queue, monkeypatch):
    q = queue; monkeypatch.setattr(discovery, "get_settings", lambda: q.settings)
    q.settings.candidate_discovery_enabled = False
    vid, request = target(q)
    with q.sessions() as db:
        assert not list(db.scalars(select(CandidateDiscoveryRun)))
        with pytest.raises(jobs.JobError) as error: discovery.enqueue(db, q.user_id, vid, request.configuration_id, "disabled-refresh")
        assert error.value.status == 503


def test_resume_assessment_claims_are_not_model_inputs(queue, monkeypatch):
    q = queue; case = prepare(q, monkeypatch)
    with q.sessions() as db:
        source = EvidenceSource(extraction_id=case.case.extraction, segment_key="s000002", location="pdf/page/2",
            page=2, method="parser", text="My DISC Dominance is 99 and IQ is 140.")
        db.add(source); db.flush()
        db.add(CandidateEvidence(extraction_id=case.case.extraction, category="projects", ordinal=1,
            fields={"name": "DISC profile", "description": source.text},
            citations=[{"source_id": source.id, "quote": source.text}]))
        db.commit()
    assert case.worker.tick()
    with q.sessions() as db:
        frozen = discovery.store.results(db, case.rid)[0].snapshot["matching"]
        assert "DISC" not in json.dumps(frozen) and "140" not in json.dumps(frozen)
        assert frozen["evidence"]


def test_disabled_queued_discovery_stops_without_model_calls(queue, monkeypatch):
    q = queue; case = prepare(q, monkeypatch)
    q.settings.candidate_discovery_enabled = False
    assert case.worker.tick()
    with q.sessions() as db:
        row = db.get(CandidateDiscoveryRun, case.rid)
        assert row.status == "failed" and row.failure_code == "discovery_disabled"
        assert not discovery.store.results(db, row.id)


def test_database_position_bounds_cannot_be_bypassed(queue, monkeypatch):
    q = queue; case = prepare(q, monkeypatch); assert case.worker.tick()
    with q.sessions() as db:
        row = discovery.store.results(db, case.rid)[0]
        # A second candidate cannot reuse a 0-9 slot; together with the range this enforces ten in SQL.
        with pytest.raises(IntegrityError):
            discovery.store.create_result(db, run_id=row.run_id, candidate_id=q.user_id, person_key=f"user:{q.user_id}",
                position=row.position, snapshot=row.snapshot, status="pending")
        db.rollback()


def test_discovery_requests_five_from_reranked_shortlist(queue, monkeypatch):
    q = queue; case = prepare(q, monkeypatch)
    captured = []
    def retrieve(db, actor, vacancy, request, **kwargs):
        captured.append(request.limit)
        return {"items": []}
    monkeypatch.setattr(discovery.retrieval, "retrieve", retrieve)
    assert case.worker.tick()
    assert captured == [5]


def test_legacy_frozen_candidates_are_keyed_by_account_and_new_ones_need_a_person():
    legacy = {"candidate_id": 7, "application_id": 1, "document_id": 1, "extraction_id": 1, "failure_code": "source_unavailable"}
    assert DiscoveryRetrievalResult(run_id=1, candidates=[legacy]).candidates[0].person is None
    assert discovery.store.frozen_person(legacy) == "user:7"
    uploaded = {**legacy, "candidate_id": None, "person": "email:a@example.test"}
    assert discovery.store.frozen_person(uploaded) == "email:a@example.test"
    with pytest.raises(ValueError): DiscoveryRetrievalResult(run_id=1, candidates=[{**legacy, "candidate_id": None}])
    # The same person twice (old account key and new key) is still one person.
    with pytest.raises(ValueError): DiscoveryRetrievalResult(run_id=1, candidates=[legacy, {**legacy, "person": "user:7"}])


def test_matchable_vacancies_list_the_approved_scorecard_and_latest_run(queue, monkeypatch):
    q = queue; case = prepare(q, monkeypatch); assert case.worker.tick()
    with q.sessions() as db:
        item = next(i for i in discovery.matchable(db, q.user_id)["items"] if i["vacancy_id"] == case.vid)
        assert item["configuration_id"] == case.cid and item["latest_run"]["id"] == case.rid
        assert discovery.matchable(db, q.user_id)["pool"] == 1  # the extracted, indexed resume
        with pytest.raises(jobs.JobError): discovery.matchable(db, case.case.candidate)


def test_matchable_counts_only_people_not_already_in_the_vacancy(queue, monkeypatch):
    q = queue; case = prepare(q, monkeypatch); assert case.worker.tick()
    with q.sessions() as db:
        item = next(i for i in discovery.matchable(db, q.user_id)["items"] if i["vacancy_id"] == case.vid)
        assert item["pool"] == 1  # the indexed resume is on another vacancy
        # For the vacancy the resume is already in, a search has no one to find.
        assert discovery.retrieval.store.pool_size(db, q.user_id, discovery.retrieval.profile(q.settings), case.case.vacancy) == 0


def test_detail_names_people_and_marks_uploaded_resumes(queue, monkeypatch):
    q = queue; case = prepare(q, monkeypatch); assert case.worker.tick(); rate(q, case, monkeypatch)
    with q.sessions() as db:
        item = discovery.detail(db, q.user_id, case.vid, case.rid)["items"][0]
        assert item["person"] == f"user:{case.case.candidate}" and item["uploaded"] is False and item["name"]


def test_approving_a_vacancy_never_starts_a_search(queue, monkeypatch):
    q = queue; monkeypatch.setattr(discovery, "get_settings", lambda: q.settings)
    q.settings.candidate_discovery_enabled = True
    target(q)
    with q.sessions() as db:
        assert not list(db.scalars(select(CandidateDiscoveryRun)))
        assert db.scalar(select(func.count()).select_from(ProcessingJob).where(ProcessingJob.task_type.like("discovery.%"))) == 0
