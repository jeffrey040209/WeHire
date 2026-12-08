"""Real PostgreSQL independent transactions, duplicate events and lease fencing."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from types import SimpleNamespace
import json
import time
import pytest
from sqlalchemy import func, select
from test_jobs_postgresql import queue
from test_admin_concurrency import isolated_admin_engine
from app.crud import jobs as store
from app.models import AssistantMessage, AssistantToolCall, LLMCall, JobResult
from app.schemas.assistant import MessageInput, AssistantSnapshot
from app.services import assistant, jobs, llm_calls
from app.core.config import Settings
from app.workers import process_jobs, handlers
from langchain_core.messages import AIMessage


_answer_number = 0


def answer_message(content="", **kwargs):
    global _answer_number
    if "tool_calls" in kwargs:
        return AIMessage(content=content, **kwargs)
    _answer_number += 1
    return AIMessage(
        content="",
        tool_calls=[
            {
                "id": f"answer-{_answer_number}",
                "name": "submit_staff_answer",
                "args": json.loads(content),
            }
        ],
    )


def configure(q, monkeypatch):
    monkeypatch.setattr(
        assistant,
        "get_settings",
        lambda: Settings(
            _env_file=None, dashscope_api_key="synthetic", scorecard_model="mock"
        ),
    )
    with q.sessions() as db:
        return assistant.create(db, q.user_id)["id"]


def test_concurrent_messages_and_crash_recovery(queue, monkeypatch):
    q = queue
    cid = configure(q, monkeypatch)

    def send(_):
        with q.sessions() as db:
            return assistant.enqueue(
                db,
                q.user_id,
                cid,
                MessageInput(content="List my vacancies"),
                "same-assistant-request",
            )["id"]

    with ThreadPoolExecutor(max_workers=6) as pool:
        ids = list(pool.map(send, range(6)))
    assert len(set(ids)) == 1
    with q.sessions() as db:
        worker = store.register_worker(db, "crashed")
        db.commit()
        lease = jobs.claim(db, worker.id)
        db.commit()
        assert lease.job_id == ids[0]
        row = store.get(db, lease.job_id)
        row.lease_expires_at = store.clock(db) - timedelta(seconds=1)
        db.commit()
        assert jobs.recover(db) == 1
        db.commit()
        row = store.get(db, lease.job_id)
        row.available_at = store.clock(db) - timedelta(seconds=1)
        db.commit()
        replacement = jobs.claim(db, worker.id)
        db.commit()
        assert replacement.attempt == 2
        result = {
            "answer": "Which vacancy would you like to inspect?",
            "references": [],
        }
        assert not jobs.complete(db, lease, result)
        db.commit()
        assert jobs.complete(db, replacement, result)
        db.commit()
        assert not jobs.complete(db, replacement, result)
        db.commit()
        assert db.scalar(select(func.count()).select_from(JobResult)) == 1
        assert (
            db.scalar(
                select(func.count())
                .select_from(AssistantMessage)
                .where(AssistantMessage.role == "assistant")
            )
            == 1
        )


def test_worker_native_loop_uses_short_transactions_and_persists_usage(
    queue, monkeypatch
):
    q = queue
    cid = configure(q, monkeypatch)
    with q.sessions() as db:
        jid = assistant.enqueue(
            db,
            q.user_id,
            cid,
            MessageInput(content="List my vacancies"),
            "native-worker-request",
        )["id"]

    class Provider:
        count = 0

        def request_tools(self, snapshot, messages, context, tools, **kwargs):
            assert q.engine.pool.checkedout() == 0
            self.count += 1
            context.record_response(
                {
                    "id": f"mock-{self.count}",
                    "model": "mock",
                    "usage": {
                        "prompt_tokens": 10,
                        "completion_tokens": 5,
                        "total_tokens": 15,
                    },
                }
            )
            if self.count == 1:
                return answer_message(
                    content="",
                    tool_calls=[{"id": "one", "name": "list_my_vacancies", "args": {}}],
                )
            return answer_message(
                content=json.dumps(
                    {
                        "kind": "factual",
                        "answer": "Your assigned vacancy is available.",
                        "reference_ids": [f"vacancy:{q.vacancy_id}"],
                    }
                )
            )

    original = assistant.staff_assistant.run
    monkeypatch.setattr(
        assistant.staff_assistant,
        "run",
        lambda context, snapshot, history, execute, **kwargs: original(
            context, snapshot, history, execute, provider=Provider()
        ),
    )
    worker = process_jobs.Worker(sessions=q.sessions)
    worker.register()
    assert worker.tick()
    with q.sessions() as db:
        assert store.get(db, jid).status == "succeeded"
        assert len(list(db.scalars(select(LLMCall)))) == 2
        assert (
            llm_calls.summary(db, jid)["llm_usage"]["reported_totals"]["total_tokens"]
            == 30
        )
        assert db.scalar(select(func.count()).select_from(AssistantToolCall)) == 1
        assert (
            db.scalar(
                select(func.count())
                .select_from(AssistantMessage)
                .where(AssistantMessage.role == "assistant")
            )
            == 1
        )


def test_retry_and_reported_usage_survive_lease_loss(queue, monkeypatch):
    q = queue
    cid = configure(q, monkeypatch)
    with q.sessions() as db:
        jid = assistant.enqueue(
            db,
            q.user_id,
            cid,
            MessageInput(content="Show workload"),
            "lease-usage-request",
        )["id"]
        worker = store.register_worker(db, "usage-worker")
        db.commit()
        lease = jobs.claim(db, worker.id)
        db.commit()
    recorder = llm_calls.Recorder(q.sessions, lease)
    call = recorder.start(
        AssistantSnapshot.model_validate(lease.payload),
        1,
        agent_name="staff_assistant",
        purpose="tool_selection",
    )
    with q.sessions() as db:
        job = store.get(db, jid)
        job.lease_expires_at = store.clock(db) - timedelta(seconds=1)
        db.commit()
        assert jobs.recover(db) == 1
        db.commit()
    recorder.response(
        call,
        {"usage": {"prompt_tokens": 13, "completion_tokens": 5, "total_tokens": 18}},
    )
    with q.sessions() as db:
        assert (
            llm_calls.summary(db, jid)["llm_usage"]["reported_totals"]["total_tokens"]
            == 18
        )
        job = store.get(db, jid)
        job.available_at = store.clock(db) - timedelta(seconds=1)
        db.commit()
        replacement = jobs.claim(db, worker.id)
        db.commit()
    next_recorder = llm_calls.Recorder(q.sessions, replacement)
    second = next_recorder.start(
        AssistantSnapshot.model_validate(replacement.payload),
        1,
        agent_name="staff_assistant",
        purpose="tool_selection",
    )
    next_recorder.finish(second, "failed", "not_run", "provider_temporary", 1)
    with q.sessions() as db:
        summary = llm_calls.summary(db, jid)["llm_usage"]
        assert summary["call_count"] == 2 and summary["unknown_usage_calls"] == 1


def test_diagnostics_persist_in_scoped_job_status(queue, monkeypatch):
    q = queue
    cid = configure(q, monkeypatch)
    with q.sessions() as db:
        jid = assistant.enqueue(
            db,
            q.user_id,
            cid,
            MessageInput(content="Select an application"),
            "diagnostic-request",
        )["id"]
        worker = store.register_worker(db, "diagnostic-worker")
        db.commit()
        lease = jobs.claim(db, worker.id)
        db.commit()
    recorder = llm_calls.Recorder(q.sessions, lease)
    call = recorder.start(
        AssistantSnapshot.model_validate(lease.payload),
        1,
        agent_name="staff_assistant",
        purpose="tool_selection",
    )
    recorder.finish(
        call,
        "completed",
        "failed",
        "invalid_model_output",
        12,
        validation_errors=[
            {"type": "missing", "path": ["kind"]},
            {"type": "assistant_unknown_reference", "path": ["reference_ids", 0]},
        ],
    )
    with q.sessions() as db:
        detail = assistant.job_status(db, q.user_id, jid)
        assert detail["llm_calls"][0]["validation_errors"] == [
            {"type": "missing", "path": ["kind"]},
            {"type": "assistant_unknown_reference", "path": ["reference_ids", 0]},
        ]
        history = assistant.history(db, q.user_id, cid)
        assert history["latest_job_id"] == jid
