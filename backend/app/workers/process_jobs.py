"""One task per process; scale workers for concurrency. PostgreSQL is the queue."""
from dataclasses import dataclass, field
from contextlib import contextmanager
from datetime import UTC, datetime
import json
import logging
import os
from pathlib import Path
import signal
from threading import Event, Thread
import time

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from app.agents.scorecard_drafting import ProviderError
from app.core.config import get_settings
from app.core.security import aware
from app.crud import jobs as store
from app.db.session import dispose_engine, session_scope
from app.services import jobs, audit
from app.services.document_processing import ProcessingError
from app.services.llm_calls import Recorder, CallLoggingError
from app.tools.tavily_search import SearchError
from app.workers.diagnostics import attempt_diagnostic, execution_diagnostic
from app.workers.trace import Trace, TracedRecorder
from app.workers.handlers import TASKS, LeaseLost, PermanentTaskError, TaskTimedOut, TransientTaskError, WorkerStopping

log = logging.getLogger("wehire.worker")


@dataclass
class Shutdown:
    requested: Event = field(default_factory=Event)
    at: float | None = None

    def request(self, *_):
        if self.at is None:
            self.at = time.monotonic()
        self.requested.set()


@dataclass
class Context:
    attempt: int
    deadline: float
    lost: Event
    shutdown: Shutdown
    grace: int
    llm_recorder: object | None = None
    data_sessions: object | None = None

    def check(self):
        if self.lost.is_set():
            raise LeaseLost()
        if time.monotonic() >= self.deadline:
            raise TaskTimedOut()
        if self.shutdown.at is not None and time.monotonic() >= self.shutdown.at + self.grace:
            raise WorkerStopping()

    def wait(self, seconds):
        until = time.monotonic() + seconds
        while True:
            self.check()
            remaining = until - time.monotonic()
            if remaining <= 0:
                return
            self.lost.wait(min(remaining, 0.1))


@contextmanager
def worker_session():
    # Bound queue SQL waits so a stalled transaction cannot pin shutdown/heartbeats.
    with session_scope() as db:
        if db.bind.dialect.name == "postgresql":
            db.execute(select(func.set_config("statement_timeout", "5000", True)))
            db.execute(select(func.set_config("lock_timeout", "4000", True)))
        yield db


class Worker:
    def __init__(self, *, sessions=worker_session, shutdown=None):
        self.sessions = sessions
        self.shutdown = shutdown or Shutdown()
        self.settings = get_settings()
        self.identifier = None
        self.trace = None

    def register(self):
        with self.sessions() as db:
            row = store.register_worker(db, f"worker-{os.getpid()}")
            audit.record(db, "worker.started", worker_id=row.id)
            db.commit()
            self.identifier = row.id
        path = Path(self.settings.worker_health_file)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(f".{os.getpid()}.tmp")
        temporary.write_text(json.dumps({"pid": os.getpid(), "worker_id": self.identifier}))
        temporary.chmod(0o600)
        temporary.replace(path)

    def renew(self, lease, done, lost):
        while not done.wait(self.settings.worker_heartbeat_seconds):
            try:
                with self.sessions() as db:
                    valid = jobs.heartbeat(db, lease, stopping=self.shutdown.requested.is_set())
                    db.commit()
                if not valid:
                    lost.set(); return
            except SQLAlchemyError:
                # Fail closed on uncertainty. Never print database errors or lease tokens.
                lost.set(); return

    def execute(self, lease):
        done, lost = Event(), Event()
        thread = Thread(target=self.renew, args=(lease, done, lost), daemon=True)
        thread.start()
        remaining = max(0, (aware(lease.deadline) - datetime.now(UTC)).total_seconds())
        context = Context(lease.attempt, time.monotonic() + remaining, lost, self.shutdown, self.settings.worker_shutdown_grace_seconds)
        self.trace = Trace.begin(self.settings, self.sessions, lease)
        context.llm_recorder = TracedRecorder(self.sessions, lease, self.trace) if self.trace else Recorder(self.sessions, lease)
        context.data_sessions = self.sessions
        try:
            definition = TASKS.get(lease.task_type)
            if definition is None or (lease.task_type == "demo.double" and not jobs.demo_allowed(self.settings)):
                self.fail(lease, "handler_unavailable", retry=False)
                return
            payload = definition.payload_schema.model_validate(lease.payload)
            data = definition.execute(context, payload)
            context.check()
            with self.sessions() as db:
                jobs.complete(db, lease, data)
                db.commit()
            if self.trace: self.trace.done(data)
        except LeaseLost:
            log.info("Lease lost for job %s; stale execution discarded", lease.job_id)
            if self.trace: self.trace.note("lease lost; result discarded")
        except CallLoggingError as error:
            self.fail(lease, error.code, retry=False, error=error)
        except SearchError as error:
            self.fail(lease, error.code, retry=error.retry, error=error)
        except ProcessingError as error:
            self.fail(lease, error.code, retry=False, error=error)
        except ProviderError as error:
            self.fail(lease, error.code, retry=error.retry, error=error)
        except TransientTaskError as error:
            self.fail(lease, "demo_transient", error=error)
        except PermanentTaskError as error:
            self.fail(lease, "demo_failed", retry=False, error=error)
        except WorkerStopping as error:
            self.fail(lease, "worker_shutdown", error=error)
        except TaskTimedOut as error:
            self.fail(lease, "task_timeout", error=error)
        except ValidationError as error:
            self.fail(lease, "invalid_payload", retry=False, error=error)
        except Exception as error:
            # Never use log.exception/traceback formatting: exception strings can contain
            # credentials, SQL parameters, prompts, model output or uploaded content.
            log.error("Task execution failed diagnostics=%s", json.dumps(execution_diagnostic(lease, error)))
            self.fail(lease, "execution_failed", error=error)
        finally:
            done.set()
            thread.join(timeout=6)
            self.trace = None

    def fail(self, lease, code, *, retry=True, error=None):
        # Value-free diagnostic for EVERY failed attempt: logged, and persisted on the job's
        # failure/retry audit event (audit_events.diagnostic) so it survives worker restarts.
        diagnostic = attempt_diagnostic(code, retry, error)
        if self.trace: self.trace.failed(code, retry, diagnostic)
        if code != "execution_failed":  # Unexpected exceptions are already logged at ERROR above.
            log.warning("Job attempt failed diagnostics=%s", json.dumps({"event": "job.attempt_failed",
                "job_id": lease.job_id, "task_type": lease.task_type, "attempt": lease.attempt, **diagnostic}))
        try:
            with self.sessions() as db:
                jobs.fail(db, lease, code, retry=retry, diagnostic=diagnostic)
                db.commit()
        except SQLAlchemyError:
            log.warning("Failure could not be saved for job %s; lease recovery will handle it", lease.job_id)

    def tick(self):
        with self.sessions() as db:
            store.touch_worker(db, self.identifier)
            jobs.recover(db)
            lease = None if self.shutdown.requested.is_set() else jobs.claim(db, self.identifier)
            db.commit()
        # The session is closed before the handler starts. Heartbeats use their own short sessions.
        if lease:
            self.execute(lease)
        return lease is not None

    def run(self):
        Path(self.settings.worker_health_file).unlink(missing_ok=True)
        try:
            while not self.shutdown.requested.is_set():
                try:
                    if self.identifier is None:
                        self.register()
                    if not self.tick():
                        self.shutdown.requested.wait(self.settings.worker_poll_seconds)
                except SQLAlchemyError:
                    log.warning("Worker database unavailable or migrations pending; retrying")
                    self.shutdown.requested.wait(self.settings.worker_poll_seconds)
        finally:
            if self.identifier is not None:
                try:
                    with self.sessions() as db:
                        store.stop_worker(db, self.identifier)
                        audit.record(db, "worker.stopped", worker_id=self.identifier)
                        db.commit()
                except SQLAlchemyError:
                    log.warning("Worker stop could not be recorded; heartbeat will expire")
            Path(self.settings.worker_health_file).unlink(missing_ok=True)


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    worker = Worker()
    signal.signal(signal.SIGTERM, worker.shutdown.request)
    signal.signal(signal.SIGINT, worker.shutdown.request)
    try:
        worker.run()
    finally:
        dispose_engine()


if __name__ == "__main__":
    main()
