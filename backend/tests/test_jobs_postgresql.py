"""Real PostgreSQL concurrency and process recovery; no existing schemas are reset."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import timedelta
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from test_admin_concurrency import isolated_admin_engine  # noqa: F401
from app.core.config import Settings
from app.core.security import password_hasher
from app.crud import jobs as store
from app.models import JobResult, ProcessingJob, Role, User, UserRole, Vacancy, VacancyAssignment, WorkerPresence
from app.schemas.jobs import EnqueueJobInput
from app.services import jobs
from app.workers import process_jobs, healthcheck
from app.workers.handlers import TASKS, TaskDefinition


@pytest.fixture
def queue(isolated_admin_engine, monkeypatch, tmp_path):
    engine = isolated_admin_engine
    settings = Settings(_env_file=None, demo_jobs_enabled=True, worker_heartbeat_seconds=0.2,
        worker_lease_seconds=2, worker_health_seconds=2, worker_poll_seconds=0.1,
        job_retry_base_seconds=1, job_retry_max_seconds=2, job_max_runtime_seconds=20,
        worker_shutdown_grace_seconds=1, worker_health_file=str(tmp_path/'health.json'))
    monkeypatch.setattr(jobs, "get_settings", lambda: settings)
    monkeypatch.setattr(process_jobs, "get_settings", lambda: settings)
    monkeypatch.setattr(healthcheck, "get_settings", lambda: settings)
    with Session(engine, expire_on_commit=False) as db:
        user = User(email="queue@example.com", password_hash=password_hasher.hash("test-only-password"))
        vacancy = Vacancy(title="Queue test")
        db.add_all([user, vacancy]); db.flush()
        db.add(UserRole(user_id=user.id, role_id=db.scalar(select(Role.id).where(Role.name == "hr"))))
        db.add(VacancyAssignment(user_id=user.id, vacancy_id=vacancy.id)); db.commit()
        user_id, vacancy_id = user.id, vacancy.id
    @contextmanager
    def sessions():
        with Session(engine, expire_on_commit=False, autoflush=False) as db:
            try: yield db
            except Exception: db.rollback(); raise
    monkeypatch.setattr(healthcheck, "session_scope", sessions)
    return SimpleNamespace(engine=engine, sessions=sessions, settings=settings, user_id=user_id, vacancy_id=vacancy_id)


def enqueue(q, key="test-queue-001", **payload):
    with q.sessions() as db:
        return jobs.enqueue(db, SimpleNamespace(user=store.user(db, q.user_id)),
            EnqueueJobInput(vacancy_id=q.vacancy_id, payload=payload), key)["id"]


def test_concurrent_duplicate_enqueue_creates_one_job(queue):
    with ThreadPoolExecutor(max_workers=8) as pool:
        identifiers = list(pool.map(lambda _: enqueue(queue), range(8)))
    assert len(set(identifiers)) == 1
    with queue.sessions() as db:
        assert db.scalar(select(func.count()).select_from(ProcessingJob)) == 1


def test_parallel_workers_claim_distinct_jobs(queue):
    q = queue
    for i in range(8): enqueue(q, f"parallel-request-{i}", value=i)
    def claim(_):
        with q.sessions() as db:
            worker = store.register_worker(db, "parallel"); db.commit()
            lease = jobs.claim(db, worker.id); db.commit()
        with q.sessions() as db:
            assert jobs.complete(db, lease, {"doubled": lease.payload["value"] * 2}); db.commit()
        return lease.job_id
    with ThreadPoolExecutor(max_workers=8) as pool:
        identifiers = list(pool.map(claim, range(8)))
    assert len(set(identifiers)) == 8
    with q.sessions() as db:
        assert db.scalar(select(func.count()).select_from(JobResult)) == 8


def test_handler_has_no_open_transaction_and_heartbeats_keep_lease(queue, monkeypatch):
    q = queue
    identifier = enqueue(q, delay_seconds=3)
    original = TASKS["demo.double"]
    def execute(context, payload):
        assert q.engine.pool.checkedout() == 0
        context.wait(3)
        with q.sessions() as db:
            assert jobs.recover(db) == 0; db.commit()
        return {"doubled": 2}
    monkeypatch.setitem(TASKS, "demo.double", TaskDefinition(original.payload_schema, original.result_schema, execute))
    worker = process_jobs.Worker(sessions=q.sessions)
    worker.register()
    assert healthcheck.healthy()
    assert worker.tick()
    with q.sessions() as db:
        assert store.get(db, identifier).status == "succeeded"


def test_worker_reports_safe_retry_and_permanent_failure(queue):
    q = queue
    # Jobs get job_max_attempts (default 2) tries: one transient failure is retried, then succeeds.
    assert q.settings.job_max_attempts == 2
    identifier = enqueue(q, transient_failures=1)
    worker = process_jobs.Worker(sessions=q.sessions); worker.register()
    for attempt in range(2):
        assert worker.tick()
        with q.sessions() as db:
            row = store.get(db, identifier)
            if attempt < 1:
                assert row.status == "queued"
                row.available_at = store.clock(db) - timedelta(seconds=1); db.commit()
    with q.sessions() as db:
        assert store.get(db, identifier).status == "succeeded"
        assert store.get(db, identifier).attempts == 2
    other = enqueue(q, "permanent-request", permanent_failure=True)
    assert worker.tick()
    with q.sessions() as db:
        assert store.get(db, other).status == "failed" and store.get(db, other).attempts == 1


def wait_until(check, timeout=15):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        if check(): return
        time.sleep(0.1)
    raise AssertionError("Worker condition was not reached")


def launch(q, tmp_path, *, grace=1):
    # schema_translate_map is a test-only per-schema isolation mechanism. The process
    # uses the same new schema through PostgreSQL's search_path, never the public DB.
    schema = q.engine.get_execution_options()["schema_translate_map"][None]
    url = q.engine.url.update_query_dict({"options": "-csearch_path=" + schema})
    env = dict(os.environ, DATABASE_URL=url.render_as_string(hide_password=False),
        APP_ENV="test", DEMO_JOBS_ENABLED="true", WORKER_POLL_SECONDS="0.1",
        WORKER_HEARTBEAT_SECONDS="0.2", WORKER_LEASE_SECONDS="2", WORKER_HEALTH_SECONDS="2",
        WORKER_SHUTDOWN_GRACE_SECONDS=str(grace), WORKER_HEALTH_FILE=str(tmp_path/'process-health.json'),
        JOB_RETRY_BASE_SECONDS="1", JOB_RETRY_MAX_SECONDS="2", JOB_MAX_RUNTIME_SECONDS="20")
    log = (tmp_path/('worker-'+str(time.monotonic_ns())+'.log')).open('w')
    process = subprocess.Popen([sys.executable, '-m', 'app.workers.process_jobs'], env=env,
        cwd=Path(__file__).resolve().parents[1], stdout=log, stderr=subprocess.STDOUT)
    return process, log


def job_status(q, identifier):
    with q.sessions() as db:
        row = store.get(db, identifier)
        return row.status, row.attempts


def test_real_process_crash_recovers_one_saved_result(queue, tmp_path):
    q = queue
    identifier = enqueue(q, delay_seconds=2)
    first, log = launch(q, tmp_path)
    second = second_log = None
    try:
        wait_until(lambda: job_status(q, identifier) == ("running", 1))
        first.kill(); first.wait(timeout=5)
        second, second_log = launch(q, tmp_path)
        wait_until(lambda: job_status(q, identifier)[0] == "succeeded", timeout=20)
        with q.sessions() as db:
            assert store.get(db, identifier).attempts == 2
            assert db.scalar(select(func.count()).select_from(JobResult)) == 1
    finally:
        for process, file in [(first, log), (second, second_log)]:
            if process is not None and process.poll() is None: process.terminate(); process.wait(timeout=8)
            if file: file.close()


@pytest.mark.parametrize("grace,expected", [(5, "succeeded"), (0, "queued")])
def test_graceful_shutdown_finishes_or_releases_current_job(queue, tmp_path, grace, expected):
    q = queue
    identifier = enqueue(q, delay_seconds=2)
    process, log = launch(q, tmp_path, grace=grace)
    try:
        wait_until(lambda: job_status(q, identifier) == ("running", 1))
        process.send_signal(signal.SIGTERM); process.wait(timeout=8)
        assert process.returncode == 0
        assert job_status(q, identifier)[0] == expected
        with q.sessions() as db:
            assert db.scalar(select(WorkerPresence.status)) == "stopped"
            assert db.scalar(select(func.count()).select_from(JobResult)) == (1 if expected == "succeeded" else 0)
    finally:
        if process.poll() is None: process.kill(); process.wait(timeout=5)
        log.close()


def test_health_rejects_missing_stale_or_stopped_worker(queue):
    q = queue
    assert not healthcheck.healthy()
    worker = process_jobs.Worker(sessions=q.sessions); worker.register()
    assert healthcheck.healthy()
    with q.sessions() as db:
        store.worker(db, worker.identifier).last_seen_at = store.clock(db) - timedelta(seconds=10); db.commit()
    assert not healthcheck.healthy()
    with q.sessions() as db:
        store.touch_worker(db, worker.identifier, stopping=True); db.commit()
    assert not healthcheck.healthy()



def test_unexpected_handler_exception_is_not_logged_or_saved(queue, monkeypatch, caplog):
    q = queue
    identifier = enqueue(q)
    original = TASKS["demo.double"]
    def execute(context, payload):
        raise RuntimeError("private-provider-secret-and-candidate-data")
    monkeypatch.setitem(TASKS, "demo.double", TaskDefinition(original.payload_schema, original.result_schema, execute))
    worker = process_jobs.Worker(sessions=q.sessions); worker.register(); worker.tick()
    with q.sessions() as db:
        assert store.get(db, identifier).failure_code == "execution_failed"
        assert store.result(db, identifier) is None
        assert all(e.reason_code in [None,"execution_failed"] for e in store.events(db, identifier))
    assert "private-provider-secret" not in caplog.text


def test_unexpected_failure_diagnostics_preserve_retry_and_atomic_results(queue, monkeypatch, caplog):
    q = queue
    q.settings.job_max_attempts = 2
    identifier = enqueue(q)
    original = TASKS['demo.double']
    private_value = 'private-test-payload-not-for-logs'

    def execute(context, payload):
        raise RuntimeError(private_value)

    monkeypatch.setitem(TASKS, 'demo.double', TaskDefinition(original.payload_schema, original.result_schema, execute))
    worker = process_jobs.Worker(sessions=q.sessions)
    worker.register()
    with caplog.at_level('ERROR', logger='wehire.worker'):
        for attempt in (1, 2):
            assert worker.tick()
            with q.sessions() as db:
                job = store.get(db, identifier)
                assert job.attempts == attempt and job.failure_code == 'execution_failed'
                assert job.status == ('queued' if attempt == 1 else 'failed')
                assert store.result(db, identifier) is None
                if attempt == 1:
                    job.available_at = store.clock(db) - timedelta(seconds=1)
                    db.commit()
    records = [json.loads(record.getMessage().split('diagnostics=', 1)[1])
        for record in caplog.records if record.name == 'wehire.worker' and 'diagnostics=' in record.getMessage()]
    assert [item['attempt'] for item in records] == [1, 2]
    assert all(item['job_id'] == identifier and item['exception_type'] == 'RuntimeError' for item in records)
    assert all(item['frames'][0]['file'] == 'app/workers/process_jobs.py' for item in records)
    assert private_value not in caplog.text
