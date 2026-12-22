"""llm_run_logs keeps a developer copy of each provider request and raw response."""
import json
import httpx
import pytest
from sqlalchemy import select
from test_jobs_postgresql import queue  # noqa: F401
from test_admin_concurrency import isolated_admin_engine  # noqa: F401
from test_scorecards_postgresql import prepare, submit
from test_llm_calls import response, usage
from test_llm_calls_postgresql import mocked_worker
from test_assistant import Recorder as AssistantRecorder, context, snapshot
from app.agents import scorecard_drafting as agent, staff_assistant
from app.agents.model_client import AlibabaProvider, ProviderError
from app.core.config import Settings
from app.models import LLMCall, LLMRunLog
from app.services.llm_calls import debug_payload, MAX_LOG_BYTES
from app.workers.process_jobs import Worker


class PayloadRecorder(AssistantRecorder):
    def __init__(self):
        super().__init__()
        self.payloads = []

    def payload(self, identifier, request, response, http_status=None, error=None):
        self.payloads.append({"call": identifier, "request": debug_payload(request),
            "response": debug_payload(response) if response else None, "http_status": http_status, "error": error})


def test_inline_images_are_replaced_and_oversized_text_is_cut():
    image = "data:image/png;base64," + "A" * 5000
    assert debug_payload({"content": [{"image_url": {"url": image}}]}) == \
        {"content": [{"image_url": {"url": f"[inline image/png omitted, {len(image)} characters]"}}]}
    small = {"messages": [{"role": "user", "content": "short"}], "temperature": 0.2, "tools": None}
    assert debug_payload(small) == small
    huge = debug_payload({"content": "x" * (MAX_LOG_BYTES + 10)})
    assert len(huge["content"]) < 21000 and huge["content"].endswith(f"[cut, {MAX_LOG_BYTES + 10} characters]")


def test_rejected_tool_reply_is_logged_with_its_reason():
    calls = [{"id": f"call-{n}", "type": "function",
        "function": {"name": "list_applications", "arguments": "{not json"}} for n in range(1, 3)]
    raw = {"id": "chatcmpl-tools", "model": "deepseek-v4.1-flash",
        "choices": [{"finish_reason": "tool_calls", "message": {"content": "", "tool_calls": calls}}]}
    provider = AlibabaProvider(Settings(_env_file=None, llm_api_key="synthetic-secret-key"),
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json=raw)))
    recorder = PayloadRecorder()
    with pytest.raises(ProviderError):
        staff_assistant.run(context(recorder), snapshot(), [{"role": "user", "content": "which applications are unreviewed?"}],
            lambda *_: pytest.fail("A rejected reply must not run tools"), provider=provider)
    assert recorder.calls[0]["error_detail"]["detail"] == "tool_arguments_invalid"
    log, retry = recorder.payloads  # the rejected reply and its one correction round, each logged
    assert log["error"] == retry["error"] == "tool_arguments_invalid" and log["http_status"] == 200 and log["response"] == raw
    assert log["request"]["messages"][-1]["content"] == "which applications are unreviewed?"
    assert log["request"]["tools"] and log["request"]["tool_choice"] == "required"
    assert "synthetic-secret-key" not in json.dumps(log)


def test_every_call_stores_its_request_and_raw_response(queue, monkeypatch):
    q = queue; vid, cid = prepare(q, monkeypatch); identifier = submit(q, vid, cid)
    raw = response(usage=usage())
    assert mocked_worker(q, monkeypatch, [(200, raw)]).tick()
    with q.sessions() as db:
        call = db.scalar(select(LLMCall).where(LLMCall.job_id == identifier))
        log = db.scalar(select(LLMRunLog).where(LLMRunLog.llm_call_id == call.id))
    assert log.http_status == 200 and log.error is None and log.response_payload == raw
    assert log.agent_name == call.agent_name == "scorecard_drafting"
    assert log.request_payload["model"] == q.settings.llm_model and log.request_payload["messages"]
    assert q.settings.llm_api_key.get_secret_value() not in json.dumps(log.request_payload)


def test_a_timed_out_call_keeps_its_request(queue, monkeypatch):
    q = queue; vid, cid = prepare(q, monkeypatch); identifier = submit(q, vid, cid)
    cls = agent.AlibabaProvider
    def timeout(request): raise httpx.ReadTimeout("slow", request=request)
    monkeypatch.setattr(agent, "AlibabaProvider", lambda: cls(q.settings, transport=httpx.MockTransport(timeout)))
    worker = Worker(sessions=q.sessions); worker.register(); assert worker.tick()
    with q.sessions() as db:
        call = db.scalar(select(LLMCall).where(LLMCall.job_id == identifier))
        log = db.scalar(select(LLMRunLog).where(LLMRunLog.llm_call_id == call.id))
    assert log.error == "timeout" and log.http_status is None and log.response_payload is None
    assert log.request_payload["messages"]
