"""API/privacy and deterministic transition checks on both supported test backends."""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from test_auth import harness, ORIGIN  # noqa: F401
from app.core.security import aware
from app.crud import jobs as store
from app.models import AuditEvent, JobResult, ProcessingJob, VacancyAssignment
from app.schemas.jobs import EnqueueJobInput
from app.services import jobs


def settings(h, monkeypatch):
    h.settings.demo_jobs_enabled = True
    monkeypatch.setattr(jobs, "get_settings", lambda: h.settings)


def headers(h, who="hr"):
    assert h.login(who=who).status_code == 200
    return {"Origin": ORIGIN, "X-CSRF-Token": h.client.get("/auth/csrf").json()["csrf_token"], "Idempotency-Key": "test-job-request-001"}


def body(h, **values):
    return {"vacancy_id": h.vacancies[0].id, "payload": {"value": 7}, **values}


def queued(h, monkeypatch, **values):
    settings(h, monkeypatch)
    head = headers(h)
    response = h.client.post("/staff/jobs", headers=head, json=body(h, **values))
    assert response.status_code == 202, response.text
    return response.json()["id"], head


def worker(h, name="test-worker"):
    row = store.register_worker(h.db, name); h.db.commit()
    return row.id


def due(h, identifier):
    row = store.get(h.db, identifier)
    row.available_at = store.clock(h.db) - timedelta(seconds=1)
    h.db.commit()


def expire(h, identifier):
    row = store.get(h.db, identifier)
    row.lease_expires_at = store.clock(h.db) - timedelta(seconds=1)
    h.db.commit()


def test_scoped_idempotency_status_and_safe_audit(harness, monkeypatch):
    h = harness
    identifier, head = queued(h, monkeypatch)
    again = h.client.post("/staff/jobs", headers=head, json=body(h)).json()
    assert again == {"id": identifier, "status": "queued", "replayed": True}
    assert h.client.post("/staff/jobs", headers=head, json=body(h, payload={"value": 8})).status_code == 409
    assert h.db.scalar(select(func.count()).select_from(ProcessingJob)) == 1
    response = h.client.get(f"/staff/jobs/{identifier}")
    data = response.json()
    assert data["attempts"] == 0 and data["result"] is None
    assert [e["action"] for e in data["audit_events"]] == ["job.enqueued", "job.enqueue_replayed"]
    assert response.headers["cache-control"] == "no-store"
    assert all(word not in response.text for word in ["lease_token", "payload_hash", "idempotency_hash", "test-job-request-001", "password", "@example.com"])
    assert data["audit_events"][0]["actor_user_id"] == h.users["hr"].id


def test_disabled_and_production_demo_is_not_available(harness, monkeypatch):
    h = harness
    h.settings.demo_jobs_enabled = False
    monkeypatch.setattr(jobs, "get_settings", lambda: h.settings)
    head = headers(h)
    assert h.client.post("/staff/jobs", headers=head, json=body(h)).status_code == 404
    h.settings.demo_jobs_enabled = True; h.settings.app_env = "production"
    assert h.client.post("/staff/jobs", headers=head, json=body(h)).status_code == 404


@pytest.mark.parametrize("extra", [{"owner_id": 1}, {"max_attempts": 99}, {"status": "succeeded"}, {"task_type": "arbitrary.import"}, {"payload": {"url": "https://example.com"}}, {"payload": {"value": "secret-password"}}, {"payload": {"delay_seconds": 1000}}])
def test_task_allowlist_and_no_mass_assignment(harness, monkeypatch, extra):
    h = harness
    settings(h, monkeypatch); head = headers(h)
    response = h.client.post("/staff/jobs", headers=head, json={**body(h), **extra})
    assert response.status_code == 422
    assert "secret-password" not in response.text


def test_csrf_assignment_application_and_candidate_boundaries(harness, monkeypatch):
    h = harness
    identifier, head = queued(h, monkeypatch, application_id=h.applications["bob"].id)
    assert h.client.post("/staff/jobs", headers={"Origin": ORIGIN}, json=body(h)).status_code == 403
    assert h.client.post("/staff/jobs", headers={**head, "Origin": "https://attacker.invalid"}, json=body(h)).status_code == 403
    assert h.client.post("/staff/jobs", headers={**head,"Idempotency-Key":"test-other-application"}, json=body(h, application_id=h.applications["carol"].id)).status_code == 404
    assert h.client.post("/staff/jobs", headers={**head,"Idempotency-Key":"short"}, json=body(h)).status_code == 422
    for name in ["manager", "bob", "carol"]:
        other = headers(h, name)
        assert h.client.get(f"/staff/jobs/{identifier}").status_code == (404 if name == "manager" else 403)
        assert h.client.post("/staff/jobs", headers=other, json=body(h)).status_code == (404 if name == "manager" else 403)
    h.client.cookies.clear()
    assert h.client.get(f"/staff/jobs/{identifier}").status_code == 401


def test_completion_is_atomic_and_replay_cannot_duplicate_result(harness, monkeypatch):
    h = harness
    identifier, head = queued(h, monkeypatch)
    lease = jobs.claim(h.db, worker(h)); h.db.commit()
    assert lease and lease.attempt == 1
    assert lease.token not in repr(lease)
    # A crash before commit must roll back BOTH result and terminal state.
    with pytest.raises(RuntimeError), h.db.begin_nested():
        assert jobs.complete(h.db, lease, {"doubled": 14})
        raise RuntimeError("simulated interruption before commit")
    assert store.result(h.db, identifier) is None
    assert store.get(h.db, identifier).status == "running"
    assert jobs.complete(h.db, lease, {"doubled": 14}); h.db.commit()
    assert not jobs.complete(h.db, lease, {"doubled": 999}); h.db.commit()
    assert jobs.recover(h.db) == 0
    assert jobs.claim(h.db, worker(h, "second")) is None
    assert h.db.scalar(select(func.count()).select_from(JobResult)) == 1
    response = h.client.get(f"/staff/jobs/{identifier}").json()
    assert response["status"] == "succeeded" and response["result"]["doubled"] == 14
    assert response["attempts"] == 1
    assert len([e for e in response["audit_events"] if e["action"] == "job.succeeded"]) == 1


def test_expired_and_replaced_worker_is_fenced(harness, monkeypatch):
    h = harness
    identifier, _ = queued(h, monkeypatch)
    first = jobs.claim(h.db, worker(h)); h.db.commit()
    expire(h, identifier)
    assert not jobs.heartbeat(h.db, first)
    assert not jobs.complete(h.db, first, {"doubled": 14})
    assert not jobs.fail(h.db, first, "demo_failed"); h.db.commit()
    assert jobs.recover(h.db) == 1; h.db.commit(); due(h, identifier)
    second = jobs.claim(h.db, worker(h, "replacement")); h.db.commit()
    assert second.attempt == 2 and second.token != first.token
    assert not jobs.complete(h.db, first, {"doubled": 999})
    assert jobs.complete(h.db, second, {"doubled": 14}); h.db.commit()
    assert store.result(h.db, identifier).data["doubled"] == 14


def test_retries_have_backoff_and_exhaustion(harness, monkeypatch):
    h = harness
    identifier, _ = queued(h, monkeypatch)
    worker_id = worker(h)
    for attempt in range(1, h.settings.job_max_attempts + 1):
        lease = jobs.claim(h.db, worker_id); h.db.commit()
        assert lease.attempt == attempt
        assert jobs.fail(h.db, lease, "demo_transient"); h.db.commit()
        job = store.get(h.db, identifier)
        if attempt < h.settings.job_max_attempts:
            assert job.status == "queued" and aware(job.available_at) > store.clock(h.db)
            assert jobs.claim(h.db, worker_id) is None
            due(h, identifier)
        else:
            assert job.status == "failed" and job.completed_at is not None
    assert store.result(h.db, identifier) is None


def test_lease_recovery_stops_after_maximum_attempts(harness, monkeypatch):
    h = harness
    identifier, _ = queued(h, monkeypatch)
    for _ in range(h.settings.job_max_attempts):
        assert jobs.claim(h.db, worker(h)); h.db.commit()
        expire(h, identifier); jobs.recover(h.db); h.db.commit(); due(h, identifier)
    assert store.get(h.db, identifier).status == "failed"
    assert jobs.claim(h.db, worker(h)) is None


def test_scope_revoked_before_execution_or_completion(harness, monkeypatch):
    h = harness
    identifier, _ = queued(h, monkeypatch)
    lease = jobs.claim(h.db, worker(h)); h.db.commit()
    h.users["hr"].is_active = False; h.db.commit()
    assert not jobs.complete(h.db, lease, {"doubled": 14}); h.db.commit()
    assert store.get(h.db, identifier).status == "failed"
    assert store.get(h.db, identifier).failure_code == "scope_revoked"
    assert store.result(h.db, identifier) is None


def test_audit_events_and_results_are_append_only(harness, monkeypatch):
    h = harness
    identifier, _ = queued(h, monkeypatch)
    lease = jobs.claim(h.db, worker(h)); h.db.commit()
    jobs.complete(h.db, lease, {"doubled": 14}); h.db.commit()
    event = h.db.scalar(select(AuditEvent).where(AuditEvent.job_id == identifier))
    with pytest.raises(ValueError), h.db.begin_nested():
        event.action = "overwrite"; h.db.flush()
    result = store.result(h.db, identifier)
    with pytest.raises(ValueError), h.db.begin_nested():
        result.data = {"doubled": 0}; h.db.flush()
    with pytest.raises(IntegrityError), h.db.begin_nested():
        h.db.add(JobResult(job_id=identifier, data={"doubled": 0})); h.db.flush()
    if h.db.bind.dialect.name == "postgresql":
        with pytest.raises(IntegrityError), h.db.begin_nested():
            h.db.execute(update(AuditEvent).where(AuditEvent.id == event.id).values(action="overwrite"))
        with pytest.raises(IntegrityError), h.db.begin_nested():
            h.db.execute(update(JobResult).where(JobResult.id == result.id).values(data={"doubled": 0}))


def test_human_vacancy_events_have_verified_actor(harness):
    h = harness
    head = headers(h)
    response = h.client.post("/staff/vacancies", headers=head, json={"title": "Audited vacancy"})
    identifier = response.json()["id"]
    event = h.db.scalar(select(AuditEvent).where(AuditEvent.vacancy_id == identifier))
    assert event.action == "vacancy.created" and event.actor_user_id == h.users["hr"].id



def test_idempotency_keys_reserved_after_soft_deletion(harness, monkeypatch):
    from app.db.soft_delete import soft_delete
    h = harness
    identifier, head = queued(h, monkeypatch)
    soft_delete(h.db, store.get(h.db, identifier)); h.db.commit()
    assert h.client.post("/staff/jobs", headers=head, json=body(h)).status_code == 409
    assert h.client.get(f"/staff/jobs/{identifier}").status_code == 404
    assert h.db.scalar(select(func.count()).select_from(ProcessingJob).execution_options(include_deleted=True)) == 1


def test_revoked_assignment_prevents_execution(harness, monkeypatch):
    from app.db.soft_delete import soft_delete
    h = harness
    identifier, _ = queued(h, monkeypatch)
    link = h.db.scalar(select(VacancyAssignment).where(VacancyAssignment.user_id == h.users["hr"].id))
    soft_delete(h.db, link); h.db.commit()
    assert jobs.claim(h.db, worker(h)) is None; h.db.commit()
    assert store.get(h.db, identifier).failure_code == "scope_revoked"
    assert store.result(h.db, identifier) is None


def test_wrong_worker_or_token_cannot_renew_or_complete(harness, monkeypatch):
    from dataclasses import replace
    h = harness
    identifier, _ = queued(h, monkeypatch)
    lease = jobs.claim(h.db, worker(h)); h.db.commit()
    for forged in [replace(lease, token="forged-token"), replace(lease, worker_id=worker(h, "other"))]:
        assert not jobs.heartbeat(h.db, forged)
        assert not jobs.complete(h.db, forged, {"doubled": 999})
        assert not jobs.fail(h.db, forged, "demo_failed")
    assert jobs.heartbeat(h.db, lease); h.db.commit()
    assert jobs.complete(h.db, lease, {"doubled": 14}); h.db.commit()


def test_configuration_errors_do_not_echo_database_credentials():
    from pydantic import ValidationError
    from app.core.config import Settings
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None, database_url="postgresql+psycopg://user:must-not-appear@localhost/db", worker_lease_seconds=2, worker_heartbeat_seconds=5)
    assert "must-not-appear" not in str(error.value)
