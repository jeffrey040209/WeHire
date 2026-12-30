"""Mocked native provider and private API tests; no live LLM requests."""

import json
import time
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
import httpx
import pytest
from langchain_core.messages import AIMessage
from sqlalchemy import select, func
from test_auth import harness, ORIGIN
from test_vacancies import headers
from app.agents import staff_assistant
from app.agents.model_client import AlibabaProvider, ProviderError
from app.core.config import Settings
from app.crud import jobs as job_store
from app.models import (
    AssistantMessage,
    AssistantConversation,
    JobResult,
    Application,
    VacancyAssignment,
    User,
)
from app.schemas.assistant import (
    AssistantSnapshot,
    MetricsInput,
    PageInput,
    VacancyInput,
)
from app.services import assistant, dashboard, assistant_reads, jobs
from test_langchain_model import Recorder as BaseRecorder
from test_review_api import setup
from app.services import recruitment_pipeline
from app.tools.staff_reads import CONTRACTS
from app.models import ProcessingJob
from app.services.llm_calls import safe_validation_errors


class Recorder(BaseRecorder):
    def finish(
        self, identifier, status, validation, error, duration, *, validation_errors=None, **options
    ):
        super().finish(identifier, status, validation, error, duration, **options)
        self.calls[identifier - 1]["validation_errors"] = validation_errors

    def start(self, snapshot, number, parent=None, **metadata):
        return super().start(snapshot, number, parent, **metadata)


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


def snapshot():
    return AssistantSnapshot(
        conversation_id=1,
        message_id=1,
        model="deepseek-v4.1-flash",
        base_url="https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
        timeout_seconds=30,
    )


def context(recorder):
    return SimpleNamespace(
        check=lambda: None, deadline=time.monotonic() + 60, llm_recorder=recorder
    )


def test_native_tools_and_final_answer_accounting():
    requests = []
    recorder = Recorder()
    executed = []

    def respond(request):
        body = json.loads(request.content)
        requests.append(body)
        assert (
            body["tool_choice"] == "required"
            and body["tools"]
            and "response_format" not in body
        )
        assert body["enable_thinking"] is False
        contract = next(
            t["function"]
            for t in body["tools"]
            if t["function"]["name"] == "submit_staff_answer"
        )
        assert set(contract["parameters"]["required"]) == {
            "kind",
            "answer",
            "reference_ids",
        }
        assert staff_assistant.AssistantAnswer.model_json_schema()["additionalProperties"] is False
        if len(requests) == 1:
            message = {
                "content": None,
                "tool_calls": [
                    {
                        "id": "call-1",
                        "type": "function",
                        "function": {"name": "list_my_vacancies", "arguments": "{}"},
                    },
                    {
                        "id": "call-2",
                        "type": "function",
                        "function": {
                            "name": "get_dashboard_metrics",
                            "arguments": "{}",
                        },
                    },
                ],
            }
            finish = "tool_calls"
        else:
            message = {
                "content": json.dumps(
                    {
                        "kind": "factual",
                        "answer": "**Two applications** require review.",
                        "reference_ids": ["metrics:self"],
                    }
                )
            }
            message = {
                "content": None,
                "tool_calls": [
                    {
                        "id": "answer-final",
                        "type": "function",
                        "function": {
                            "name": "submit_staff_answer",
                            "arguments": message["content"],
                        },
                    }
                ],
            }
            finish = "tool_calls"
        return httpx.Response(
            200,
            json={
                "id": f"request-{len(requests)}",
                "model": "mock",
                "choices": [{"finish_reason": finish, "message": message}],
                "usage": {
                    "prompt_tokens": 20,
                    "completion_tokens": 10,
                    "total_tokens": 30,
                },
            },
        )

    provider = AlibabaProvider(
        Settings(_env_file=None, llm_api_key="synthetic"),
        transport=httpx.MockTransport(respond),
    )

    def execute(name, args):
        executed.append(name)
        return {
            "data": {"applications": 2},
            "references": [
                {
                    "id": "metrics:self",
                    "label": "Metrics",
                    "url": "/staff",
                    "vacancy_ids": [],
                }
            ],
        }

    result = staff_assistant.run(
        context(recorder),
        snapshot(),
        [{"role": "user", "content": "What needs review?"}],
        execute,
        provider=provider,
    )
    assert len(requests) == len(recorder.calls) == 2 and len(executed) == 2
    assert sum(c["usage"]["total_tokens"] for c in recorder.calls) == 60
    assert result["references"][0]["url"] == "/staff"
    assert requests[1]["messages"][-1]["role"] == "tool"


@pytest.mark.parametrize("kind", ["clarification", "unsupported"])
def test_nonfactual_answer_needs_no_tools(kind):
    class Provider:
        def request_tools(self, *args, **kwargs):
            return answer_message(
                content=json.dumps(
                    {
                        "kind": kind,
                        "answer": "Which assigned vacancy do you mean?",
                        "reference_ids": [],
                    }
                )
            )

    result = staff_assistant.run(
        context(Recorder()),
        snapshot(),
        [],
        lambda *_: pytest.fail("No tool needed"),
        provider=Provider(),
    )
    assert result["references"] == []


def test_unknown_citations_and_unbounded_loop_rejected():
    class Invalid:
        def request_tools(self, *args, **kwargs):
            return answer_message(
                content=json.dumps(
                    {
                        "kind": "factual",
                        "answer": "Invented count",
                        "reference_ids": ["vacancy:999"],
                    }
                )
            )

    rec = Recorder()
    # The invented id is dropped; the unreferenced fact gets one correction and is then shown only as a
    # clarification with no references, never as a verified finding.
    result = staff_assistant.run(context(rec), snapshot(), [], lambda *_: {}, provider=Invalid())
    assert result["references"] == [] and len(rec.calls) <= 2

    class Loop:
        def request_tools(self, *args, **kwargs):
            return answer_message(
                content="",
                tool_calls=[{"id": "again", "name": "list_my_vacancies", "args": {}}],
            )

    with pytest.raises(ProviderError):
        staff_assistant.run(
            context(Recorder()),
            snapshot(),
            [],
            lambda *_: {"data": {}, "references": []},
            provider=Loop(),
        )


def test_invalid_arguments_cannot_inject_identity():
    class Provider:
        def request_tools(self,*args,**kwargs):return answer_message(tool_calls=[{'id':'bad','name':'list_my_vacancies','args':{'user_id':999}}])
    recorder=Recorder()
    with pytest.raises(ProviderError):staff_assistant.run(context(recorder),snapshot(),[],lambda *_:pytest.fail('Identity injection reached service'),provider=Provider())
    assert len(recorder.calls)<=staff_assistant.MAX_ROUNDS+1  # bounded: the model is told, the service is never called


def test_private_api_idempotency_csrf_and_atomic_completion(harness, monkeypatch):
    h = harness
    monkeypatch.setattr(
        assistant,
        "get_settings",
        lambda: Settings(
            _env_file=None, llm_api_key="synthetic", llm_model="mock"
        ),
    )
    head = headers(h, "hr")
    base = "/staff/assistant/conversations"
    assert h.client.post(base, headers={"Origin": ORIGIN}).status_code == 403
    response = h.client.post(base, headers=head)
    assert response.status_code == 201, response.text
    cid = response.json()["id"]
    url = f"{base}/{cid}/messages"

    def send(key, text="Which vacancies?"):
        return h.client.post(
            url, headers={**head, "Idempotency-Key": key}, json={"content": text}
        )

    first = send("assistant-message-001")
    assert first.status_code == 202, first.text
    jid = first.json()["id"]
    assert send("assistant-message-001").json()["id"] == jid
    assert send("assistant-message-001", "Different content").status_code == 409
    assert send("assistant-message-002").status_code == 409
    assert h.client.get(url).json()["pending_job_id"] == jid
    worker = job_store.register_worker(h.db, "assistant-test")
    h.db.commit()
    lease = jobs.claim(h.db, worker.id)
    h.db.commit()
    assert lease.job_id == jid
    data = {
        "answer": "Your vacancy is available.",
        "references": [
            assistant_reads.reference(
                "vacancy", h.vacancies[0].id, h.vacancies[0].id, "Vacancy"
            )
        ],
    }
    assert jobs.complete(h.db, lease, data)
    h.db.commit()
    assert not jobs.complete(h.db, lease, data)
    h.db.commit()
    assert h.db.scalar(select(func.count()).select_from(JobResult)) == 1
    assert (
        h.db.scalar(
            select(func.count())
            .select_from(AssistantMessage)
            .where(AssistantMessage.role == "assistant")
        )
        == 1
    )
    assert (
        h.client.get(f"/staff/assistant/jobs/{jid}").json()["result"]["answer"]
        == data["answer"]
    )
    headers(h, "manager")
    assert h.client.get(url).status_code == 404
    assert h.client.get(f"/staff/assistant/jobs/{jid}").status_code == 404
    headers(h, "bob")
    assert h.client.get(base).status_code == 403
    headers(h, "hr")
    h.db.delete(
        h.db.scalar(
            select(VacancyAssignment).where(
                VacancyAssignment.user_id == h.users["hr"].id
            )
        )
    )
    h.db.commit()
    assert "Access to" in h.client.get(url).json()["items"][-1]["content"]


def test_metrics_unpaginated_scope_and_tool_permissions(harness):
    h = harness
    head = headers(h, "hr")
    h.vacancies[0].status = "approved"
    h.db.commit()
    # There are two applications in the assigned vacancy and one outside it.
    metric = dashboard.metrics(h.db, h.users["hr"].id, MetricsInput())
    assert metric["applications"] == 2 and metric["awaiting_review"] == 2
    assert sum(x["count"] for x in metric["trend"]) == 2
    assert metric["recommendations"]["processing_issue"] == 2
    assert h.client.get("/staff/dashboard/metrics").status_code == 200
    assert (
        h.client.get(
            "/staff/dashboard/metrics?start_date=2026-12-08&end_date=2026-01-01"
        ).status_code
        == 422
    )
    assert (
        h.client.get(
            f"/staff/dashboard/metrics?vacancy_id={h.vacancies[1].id}"
        ).status_code
        == 404
    )
    value, refs = assistant_reads.read(
        h.db, h.users["hr"].id, "list_my_vacancies", PageInput(limit=1)
    )
    assert value["total"] == 1 and refs[1]["vacancy_id"] == h.vacancies[0].id
    with pytest.raises(jobs.JobError):
        assistant_reads.read(
            h.db,
            h.users["manager"].id,
            "get_vacancy_details",
            VacancyInput(vacancy_id=h.vacancies[0].id),
        )
    with pytest.raises(jobs.JobError):
        dashboard.metrics(h.db, h.users["bob"].id, MetricsInput())


def test_metrics_count_all_records_and_inclusive_dates(harness):
    h = harness
    h.vacancies[0].status = "approved"
    for i in range(28):
        user = User(email=f"metric-{i}@example.com", password_hash="synthetic")
        h.db.add(user)
        h.db.flush()
        h.db.add(Application(candidate_user_id=user.id, vacancy_id=h.vacancies[0].id))
    h.db.commit()
    result = dashboard.metrics(h.db, h.users["hr"].id, MetricsInput())
    assert result["applications"] == 30 and result["awaiting_review"] == 30
    assert result["by_vacancy"][0]["count"] == 30
    assert (
        dashboard.metrics(
            h.db,
            h.users["hr"].id,
            MetricsInput(start_date="2000-01-01", end_date="2000-01-01"),
        )["applications"]
        == 0
    )


def test_metrics_cover_active_vacancies_only(harness):
    h = harness
    hr = h.users["hr"].id
    vacancy = h.vacancies[0]
    # Draft: nothing on the dashboard, and the vacancy filter refuses it.
    assert dashboard.metrics(h.db, hr, MetricsInput())["applications"] == 0
    with pytest.raises(jobs.JobError) as refused:
        dashboard.metrics(h.db, hr, MetricsInput(vacancy_id=vacancy.id))
    assert refused.value.status == 404
    vacancy.status = "approved"
    h.db.commit()
    live = dashboard.metrics(h.db, hr, MetricsInput())
    assert live["applications"] == 2 and live["active_vacancies"] == 1
    assert [row["vacancy_id"] for row in live["by_vacancy"]] == [vacancy.id]
    # Category links point at the vacancy that holds the matching applications.
    assert live["link_vacancy"]["decision"]["not_reviewed"] == vacancy.id
    assert live["link_vacancy"]["recommendation"]["processing_issue"] == vacancy.id
    assert dashboard.metrics(h.db, hr, MetricsInput(vacancy_id=vacancy.id))["applications"] == 2
    vacancy.status = "archived"
    h.db.commit()
    archived = dashboard.metrics(h.db, hr, MetricsInput())
    assert archived["applications"] == 0 and archived["active_vacancies"] == 0
    assert archived["by_vacancy"] == [] and archived["link_vacancy"]["decision"] == {}


def test_provider_failure_is_single_accounted_request():
    recorder = Recorder()

    def respond(request):
        return httpx.Response(
            503,
            json={
                "id": "mock-error",
                "usage": {
                    "prompt_tokens": 10,
                    "completion_tokens": 0,
                    "total_tokens": 10,
                },
            },
        )

    provider = AlibabaProvider(
        Settings(_env_file=None, llm_api_key="synthetic"),
        transport=httpx.MockTransport(respond),
    )
    with pytest.raises(ProviderError) as error:
        staff_assistant.run(
            context(recorder), snapshot(), [], lambda *_: {}, provider=provider
        )
    assert error.value.retry and len(recorder.calls) == 1
    assert recorder.calls[0]["usage"]["total_tokens"] == 10


def test_all_tools_use_scoped_read_services_without_mutations(harness, monkeypatch):

    monkeypatch.setattr(recruitment_pipeline, "enabled", lambda: False)

    h = harness
    application, base, head, worker, result = setup(h, monkeypatch)
    before = h.db.scalar(select(func.count()).select_from(ProcessingJob))
    with h.db.no_autoflush:
        for name, (schema, _) in CONTRACTS.items():
            if name == "compare_applications":
                continue  # Needs two applications; covered in test_assistant_actions.
            args = {}
            if "application_id" in schema.model_fields:
                args["application_id"] = application.id
            if "vacancy_id" in schema.model_fields:
                args["vacancy_id"] = application.vacancy_id
            value, refs = assistant_reads.read(
                h.db, h.users["hr"].id, name, schema.model_validate(args)
            )
            assert isinstance(value, dict) and refs, name
            assert assistant.references_visible(h.db, h.users["hr"].id, refs), name
            assert not h.db.new and not h.db.dirty
    assert h.db.scalar(select(func.count()).select_from(ProcessingJob)) == before


@pytest.mark.parametrize(
    "content,expected,path",
    [
        ("{}", "missing", ["kind"]),
        ("not JSON", "json_invalid", []),
        (
            json.dumps({"kind": "factual", "answer": "Fact", "reference_ids": []}),
            "assistant_references_required",
            ["reference_ids"],
        ),
        (
            json.dumps(
                {
                    "kind": "factual",
                    "answer": "Fact",
                    "reference_ids": ["private-invalid-id"],
                }
            ),
            "assistant_references_required",  # the unknown id is dropped, leaving the fact unreferenced
            ["reference_ids"],
        ),
    ],
)
def test_specific_value_free_validation_feedback(content, expected, path):

    with pytest.raises(ValueError) as error:
        staff_assistant.validate_answer(content, {"vacancy:1": {}})
    feedback = staff_assistant.validation_feedback(error.value)
    assert {"type": expected, "path": path} in feedback
    assert safe_validation_errors(feedback) == feedback
    assert "Private response" not in json.dumps(
        feedback
    ) and "private-invalid-id" not in json.dumps(feedback)


def test_settled_answers_never_show_unverified_references_or_links():
    allowed = {"vacancy:1": {}}
    repeated = staff_assistant.validate_answer(json.dumps({"kind": "factual", "answer": "Fact",
        "reference_ids": ["vacancy:1", "vacancy:1", "private-invalid-id"]}), allowed)
    assert repeated.reference_ids == ["vacancy:1"] and repeated.kind == "factual"
    linked = staff_assistant.validate_answer(json.dumps({"kind": "clarification",
        "answer": "See [the role](https://private.example) or https://private.example now", "reference_ids": []}), allowed)
    assert "http" not in linked.answer and "the role" in linked.answer
    odd = staff_assistant.validate_answer(json.dumps({"kind": "Wrong", "answer": "Which vacancy?", "reference_ids": []}), allowed)
    assert odd.kind == "clarification"
    # On the correction round an answer still without a verified reference is shown as a clarification.
    unverified = staff_assistant.validate_answer(json.dumps({"kind": "factual", "answer": "There are 3 roles",
        "reference_ids": []}), allowed, lenient=True)
    assert unverified.kind == "clarification" and unverified.reference_ids == []


def test_repair_receives_specific_errors_and_diagnostics_survive_success():
    class Provider:
        def request_tools(self,*args,**kwargs):return answer_message(content='{}')
    recorder=Recorder()
    with pytest.raises(ProviderError):staff_assistant.run(context(recorder),snapshot(),[],lambda *_:{},provider=Provider())
    assert len(recorder.calls)==2 and recorder.calls[1]['metadata']['purpose']=='repair'  # one correction, then fail
    assert recorder.calls[0]['validation_errors'][0]=={'type':'missing','path':['kind']}


def test_unknown_field_names_are_not_logged():
    with pytest.raises(ValueError) as error:
        staff_assistant.validate_answer(
            json.dumps(
                {
                    "kind": "clarification",
                    "answer": "Which vacancy?",
                    "private-identity-value": "secret",
                }
            ),
            {},
        )
    feedback = staff_assistant.validation_feedback(error.value)
    assert {"type": "missing", "path": ["reference_ids"]} in feedback  # the extra key itself is ignored
    assert "private-identity-value" not in json.dumps(
        feedback
    ) and "secret" not in json.dumps(feedback)


def test_plain_text_answer_is_repaired_into_native_contract():
    class Provider:
        def request_tools(self,*args,**kwargs):return AIMessage(content='Which application should I summarise?')
    recorder=Recorder()
    result=staff_assistant.run(context(recorder),snapshot(),[],lambda *_:pytest.fail('Unexpected read'),provider=Provider())
    assert result['answer']=='Which application should I summarise?' and result['references']==[] and len(recorder.calls)==1


def test_mixed_final_and_read_calls_do_not_execute_reads():
    class Provider:
        def request_tools(self,*args,**kwargs):return AIMessage(content='',tool_calls=[{'id':'read','name':'list_my_vacancies','args':{}},{'id':'final','name':'submit_staff_answer','args':{'kind':'clarification','answer':'Which role?','reference_ids':[]}}])
    recorder=Recorder()
    result=staff_assistant.run(context(recorder),snapshot(),[],lambda *_:pytest.fail('Mixed reply executed a read'),provider=Provider())
    assert result['answer']=='Which role?' and len(recorder.calls)==1


def test_clarification_may_cite_verified_records_and_unsupported_drops_citations():
    refs = {"vacancy:1": {}}
    clarification = staff_assistant.validate_answer(
        json.dumps({"kind": "clarification", "answer": "Which role?", "reference_ids": ["vacancy:1"]}), refs)
    assert clarification.reference_ids == ["vacancy:1"]
    unsupported = staff_assistant.validate_answer(
        json.dumps({"kind": "unsupported", "answer": "I can't do that.", "reference_ids": ["vacancy:1"]}), refs)
    assert unsupported.reference_ids == []
    unknown = staff_assistant.validate_answer(
        json.dumps({"kind": "clarification", "answer": "Which role?", "reference_ids": ["vacancy:9"]}), refs)
    assert unknown.reference_ids == []  # a record the tools never returned is dropped, never shown


def test_reply_about_a_prepared_card_needs_no_reference():
    # A market salary card has no vacancy to cite (request #393); without a card the rule holds.
    content = json.dumps({"kind": "factual", "answer": "The card is ready below.", "reference_ids": []})
    assert staff_assistant.validate_answer(content, {}, prepared_card=True).reference_ids == []
    with pytest.raises(staff_assistant.AnswerValidationError, match="assistant_references_required"):
        staff_assistant.validate_answer(content, {})


def test_full_list_page_may_cite_every_application_and_vacancy():
    # A 25-row page across vacancies cites the scope, 25 applications and their vacancies (request #338).
    ids = ["scope:self"] + [f"application:{i}" for i in range(1, 26)] + [f"vacancy:{i}" for i in range(1, 26)]
    refs = {key: {} for key in ids}
    answer = staff_assistant.validate_answer(
        json.dumps({"kind": "factual", "answer": "14 are unreviewed.", "reference_ids": ids}), refs)
    assert len(answer.reference_ids) == 51
    with pytest.raises(ValueError):
        staff_assistant.validate_answer(json.dumps(
            {"kind": "factual", "answer": "Too many.", "reference_ids": [f"x:{i}" for i in range(61)]}), {})


def test_history_lists_each_conversation_by_its_first_question_most_recent_first(harness):
    h = harness
    head = headers(h, "hr")
    base = "/staff/assistant/conversations"
    older, newer, empty = (h.client.post(base, headers=head).json()["id"] for _ in range(3))
    now = datetime.now(UTC)
    long_question = "Compare   the top three candidates\nfor the Software Engineer role " + "and explain why " * 6
    h.db.add_all([
        AssistantMessage(conversation_id=older, role="user", content="  Which applications\nneed review?  ", created_at=now - timedelta(days=2)),
        AssistantMessage(conversation_id=older, role="assistant", content="Four are waiting.", created_at=now - timedelta(minutes=5)),
        AssistantMessage(conversation_id=older, role="user", content="Thanks", created_at=now - timedelta(minutes=4)),
        AssistantMessage(conversation_id=newer, role="user", content=long_question, created_at=now - timedelta(hours=3)),
    ])
    h.db.commit()
    items = h.client.get(base).json()["items"]
    # Most recently active first: the empty one was just started, and the older conversation's last message (4 minutes
    # ago) is newer than anything in the newer one (3 hours ago).
    assert [i["id"] for i in items] == [empty, older, newer]
    by_id = {i["id"]: i for i in items}
    assert by_id[older]["title"] == "Which applications need review?"
    assert by_id[empty]["title"] is None and by_id[empty]["last_at"] == by_id[empty]["created_at"]
    title = by_id[newer]["title"]
    assert len(title) == 80 and title.endswith("…") and title.startswith("Compare the top three candidates for the Software")
    assert by_id[older]["last_at"] > by_id[newer]["last_at"]
