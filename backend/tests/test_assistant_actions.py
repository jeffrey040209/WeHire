"""Confirm-only assistant action cards: proposals never write; only the owner's confirmation executes."""

import json
from datetime import timedelta
import httpx
import pytest
from sqlalchemy import select, func
from test_auth import harness, ORIGIN
from test_vacancies import headers
from test_review_api import setup
from test_assistant import Recorder, context, snapshot
from app.agents import staff_assistant
from app.agents.model_client import AlibabaProvider
from app.core.config import Settings
from app.crud import assistant as store
from app.models import AssistantAction, ProcessingJob, ScreeningDecision, VacancyAssignment
from app.prompts.rendering import render_prompt
from app.prompts.staff_assistant import SYSTEM_PROMPT
from app.schemas.assistant import CompareInput, DecisionProposalInput, ReassessInput, AssistantAnswer
from app.schemas.review import RecommendationSnapshot
from app.services import assistant, assistant_actions, assistant_reads, candidate_discovery, discovery, jobs, recruitment_pipeline, review
from app.tools.staff_actions import ACTION_CONTRACTS


def quiet(monkeypatch):
    """Background discovery/indexing jobs would otherwise be claimed before the screening jobs."""
    monkeypatch.setattr(discovery, "enabled", lambda: False)
    monkeypatch.setattr(candidate_discovery, "enqueue", lambda *args, **kwargs: None)


def recommended(h, monkeypatch):
    """An application with a matching result and a completed AI recommendation."""
    monkeypatch.setattr(recruitment_pipeline, "enabled", lambda: False)
    quiet(monkeypatch)
    app, base, head, worker, row = setup(h, monkeypatch)
    url = f"/staff/applications/{app.id}"
    response = h.client.post(url + "/recommendation-jobs", headers={**head, "Idempotency-Key": "actions-rec-001"},
        json={"screening_result_id": row.id})
    assert response.status_code == 202, response.text
    lease = jobs.claim(h.db, worker)
    h.db.commit()
    RecommendationSnapshot.model_validate(lease.payload)
    assert jobs.complete(h.db, lease, {"output": {"category": "requirement_check", "rationale": "Mandatory answers have not been supplied.",
        "strengths": [], "gaps": [], "human_review_required": True}, "model_calls": 1})
    h.db.commit()
    return app, head


def card(h, user, tool_input, name="record_decision"):
    """Propose with no writes, then persist the card as the worker's finish() would."""
    with h.db.no_autoflush:
        view, refs, proposal = assistant_actions.propose(h.db, user.id, name, tool_input)
        assert not h.db.new and not h.db.dirty
    assert view["status"] == "awaiting_staff_confirmation" and "Nothing has been saved" in view["notice"]
    assert assistant.references_visible(h.db, user.id, refs)
    conversation = store.add_conversation(h.db, user.id)
    message = store.add_message(h.db, conversation_id=conversation.id, role="assistant", content="Card ready.", references=refs)
    assistant_actions.save(h.db, user.id, conversation.id, message.id, [proposal])
    h.db.commit()
    return h.db.scalar(select(AssistantAction).where(AssistantAction.message_id == message.id)), conversation


def test_decision_card_confirms_once_through_review_service(harness, monkeypatch):
    h = harness
    app, head = recommended(h, monkeypatch)
    hr = h.users["hr"]
    row, conversation = card(h, hr, DecisionProposalInput(application_id=app.id, outcome="shortlist", remark="Strong API work."))
    assert row.proposal["defaults"] == {"outcome": "shortlist", "remark": "Strong API work."}
    labels = {d["label"] for d in row.proposal["details"]}
    assert {"Candidate", "Rubric points", "AI review", "Current decision"} <= labels
    history = h.client.get(f"/staff/assistant/conversations/{conversation.id}/messages").json()
    assert history["items"][-1]["actions"][0]["status"] == "proposed"
    assert "params" not in history["items"][-1]["actions"][0]

    url = f"/staff/assistant/actions/{row.id}/confirm"
    body = {"edits": {"outcome": "hold", "remark": "Check notice period."}}
    assert h.client.post(url, headers={"Origin": ORIGIN}, json=body).status_code == 403
    assert h.client.post(url, headers=head, json={"edits": {"outcome": "maybe"}}).status_code == 422
    first = h.client.post(url, headers=head, json=body)
    assert first.status_code == 200, first.text
    assert first.json()["status"] == "confirmed" and first.json()["result"]["outcome"] == "hold"
    assert h.client.post(url, headers=head, json=body).json()["status"] == "confirmed"
    assert h.db.scalar(select(func.count()).select_from(ScreeningDecision)) == 1
    decision = h.client.get(f"/staff/applications/{app.id}/review").json()["decisions"][0]
    assert decision["outcome"] == "hold" and decision["remark"] == "Check notice period." and decision["via_assistant"] is True
    assert h.client.post(f"/staff/assistant/actions/{row.id}/dismiss", headers=head).status_code == 409

    headers(h, "manager")
    assert h.client.post(url, headers=head, json=body).status_code in {403, 404}


def test_dismissed_expired_and_revoked_cards_never_execute(harness, monkeypatch):
    h = harness
    app, head = recommended(h, monkeypatch)
    hr = h.users["hr"]
    dismissed, _ = card(h, hr, DecisionProposalInput(application_id=app.id))
    assert dismissed.proposal["defaults"]["outcome"] is None
    assert h.client.post(f"/staff/assistant/actions/{dismissed.id}/dismiss", headers=head).json()["status"] == "dismissed"
    body = {"edits": {"outcome": "reject"}}
    assert h.client.post(f"/staff/assistant/actions/{dismissed.id}/confirm", headers=head, json=body).status_code == 409

    stale, _ = card(h, hr, DecisionProposalInput(application_id=app.id))
    stale.created_at = stale.created_at - timedelta(days=2)
    h.db.commit()
    response = h.client.post(f"/staff/assistant/actions/{stale.id}/confirm", headers=head, json=body)
    assert response.status_code == 409 and "expired" in response.json()["detail"]

    revoked, _ = card(h, hr, DecisionProposalInput(application_id=app.id))
    for assignment in h.db.scalars(select(VacancyAssignment).where(VacancyAssignment.user_id == hr.id,
            VacancyAssignment.vacancy_id == app.vacancy_id)).all():
        h.db.delete(assignment)
    h.db.commit()
    assert h.client.post(f"/staff/assistant/actions/{revoked.id}/confirm", headers=head, json=body).status_code == 404
    assert h.db.scalar(select(func.count()).select_from(ScreeningDecision)) == 0


def test_changed_screening_inputs_reject_an_old_decision_card(harness, monkeypatch):
    h = harness
    app, head = recommended(h, monkeypatch)
    row, _ = card(h, h.users["hr"], DecisionProposalInput(application_id=app.id))
    row.proposal = {**row.proposal, "params": {**row.proposal["params"],
        "review_context": {**row.proposal["params"]["review_context"], "document_id": 999}}}
    h.db.commit()
    response = h.client.post(f"/staff/assistant/actions/{row.id}/confirm", headers=head, json={"edits": {"outcome": "shortlist"}})
    assert response.status_code == 409 and "changed" in response.json()["detail"]
    assert h.db.get(AssistantAction, row.id).status == "proposed"


def test_decision_needs_a_current_recommendation(harness, monkeypatch):
    h = harness
    monkeypatch.setattr(recruitment_pipeline, "enabled", lambda: False)
    quiet(monkeypatch)
    app, *_ = setup(h, monkeypatch)
    with pytest.raises(assistant_actions.Unavailable, match="reassess_matching"):
        assistant_actions.propose(h.db, h.users["hr"].id, "record_decision", DecisionProposalInput(application_id=app.id))


def test_reassessment_card_queues_one_recommendation_job(harness, monkeypatch):
    h = harness
    app, head = recommended(h, monkeypatch)
    monkeypatch.setattr(assistant_actions, "get_settings", lambda: h.settings)
    monkeypatch.setattr(assistant_actions, "configured", lambda settings: True)
    monkeypatch.setattr(review, "configured", lambda settings: True)
    before = h.db.scalar(select(func.count()).select_from(ProcessingJob))
    row, _ = card(h, h.users["hr"], ReassessInput(application_id=app.id, scope="recommendation"), "reassess_matching")
    assert h.db.scalar(select(func.count()).select_from(ProcessingJob)) == before
    url = f"/staff/assistant/actions/{row.id}/confirm"
    first = h.client.post(url, headers=head, json={})
    assert first.status_code == 200, first.text
    assert h.client.post(url, headers=head, json={}).json()["result"]["job_id"] == first.json()["result"]["job_id"]
    assert h.db.scalar(select(func.count()).select_from(ProcessingJob)) == before + 1


def test_confirmed_card_reports_job_progress_and_salary_range(harness, monkeypatch):
    """A confirmed card follows the job it started, so the chat can show the outcome (e.g. the salary range)."""
    from app.models.workflow import JobResult
    h = harness
    app, head = recommended(h, monkeypatch)
    monkeypatch.setattr(assistant_actions, "get_settings", lambda: h.settings)
    monkeypatch.setattr(assistant_actions, "configured", lambda settings: True)
    monkeypatch.setattr(review, "configured", lambda settings: True)
    row, _ = card(h, h.users["hr"], ReassessInput(application_id=app.id, scope="recommendation"), "reassess_matching")
    url = f"/staff/assistant/actions/{row.id}"
    assert h.client.get(url).json()["progress"] is None  # nothing started yet
    confirmed = h.client.post(url + "/confirm", headers=head, json={}).json()
    assert confirmed["progress"] == {"status": "queued", "failure_reason": None}
    job = h.db.get(ProcessingJob, confirmed["result"]["job_id"])
    # Treat the same job as a finished salary run to check the range the card displays.
    stored = h.db.get(AssistantAction, row.id); h.db.refresh(stored); stored.tool = "start_salary_research"
    job.status = "succeeded"
    h.db.add(JobResult(job_id=job.id, data={"as_of": "2026-12-14", "interpretation": {"summary": "Junior roles cluster near MYR 5k."},
        "calculation": {"status": "proposal", "minimum": 4500.0, "maximum": 5500.0, "currency": "MYR", "period": "month",
            "included": [{"source_id": "source-4", "minimum": "4000.00", "maximum": "5000.00"}, {"source_id": "source-6"},
                {"source_id": "source-7"}]},
        "sources": [{"source_id": "source-4", "url": "https://www.example.my/guide", "title": "Salary  guide 2026"},
            {"source_id": "source-6", "url": "javascript:alert(1)", "title": "Unsafe"}]}))
    h.db.commit()
    progress = h.client.get(url).json()["progress"]
    assert progress["status"] == "succeeded" and progress["salary"] == {"status": "proposal", "minimum": 4500.0, "maximum": 5500.0,
        "currency": "MYR", "period": "month", "sources": 3, "summary": "Junior roles cluster near MYR 5k.", "as_of": "2026-12-14",
        "issue": None, "required": None, "market": False,
        # Only sources with a web link are listed (source-7 has no page, source-6 an unsafe URL).
        "evidence": [{"title": "Salary guide 2026", "url": "https://www.example.my/guide", "site": "example.my",
            "minimum": "4000.00", "maximum": "5000.00"}]}
    h.login("carol")
    assert h.client.get(url).status_code in {403, 404}


def test_compare_reads_one_vacancy_without_assessments(harness, monkeypatch):
    h = harness
    app, _ = recommended(h, monkeypatch)
    with pytest.raises(ValueError):
        CompareInput(application_ids=[app.id, app.id])
    with pytest.raises(ValueError):
        CompareInput(application_ids=[app.id])
    other = h.db.get(type(app), app.id)
    with h.db.no_autoflush:
        value, refs = assistant_reads.compare(h.db, h.users["hr"].id,
            CompareInput.model_construct(application_ids=[app.id, other.id]))
        assert not h.db.new and not h.db.dirty
    item = value["items"][0]
    assert item["review_category"] == "requirement_check" and item["criteria"] and "disc" not in json.dumps(value).lower()
    assert "latest_decision" not in item and "decision" not in json.dumps(value).lower()
    assert "0-4" in value["rating_scale"] and all(0 <= c["rating"] <= 4 for c in item["criteria"] if c["rating"] is not None)
    assert refs[0]["id"] == f"application:{app.id}"
    assert refs[0]["url"] == f"/staff/resumes?vacancy_id={app.vacancy_id}&application_id={app.id}"
    legacy = {**refs[0], "url": f"/staff/resumes?vacancy_id={app.vacancy_id}"}
    other = {**refs[0], "url": f"/staff/resumes?vacancy_id={app.vacancy_id}&application_id={app.id + 1}"}
    assert assistant.references_visible(h.db, h.users["hr"].id, [refs[0]])
    assert assistant.references_visible(h.db, h.users["hr"].id, [legacy])
    assert not assistant.references_visible(h.db, h.users["hr"].id, [other])


def test_prompt_renders_and_every_action_tool_is_offered():
    rendered = render_prompt(SYSTEM_PROMPT, output_schema=AssistantAnswer.model_json_schema(),
        max_rounds=staff_assistant.MAX_ROUNDS, max_tools=staff_assistant.MAX_TOOLS, max_actions=staff_assistant.MAX_ACTIONS)
    for name in ACTION_CONTRACTS:
        assert name in rendered
    assert "Never choose, suggest or preselect an outcome" in rendered
    assert "never a request" in rendered
    assert "Greetings, thanks and small talk" in rendered and "Never label such a reply kind=factual" in rendered


def test_greeting_reply_never_fails_the_turn():
    # "hello" came back as kind=factual with no references and failed the turn (requests 538, 539, 542).
    reply = '{"kind": "clarification", "answer": "Hi! How can I help with applications, screening or vacancies?", "reference_ids": []}'
    factual = reply.replace("clarification", "factual")
    assert staff_assistant.validate_answer(reply, set()).kind == "clarification"
    # Written before any tool ran, short and without figures: shown as a clarification, not failed.
    assert staff_assistant.validate_answer(factual, set(), consulted=False).kind == "clarification"


def test_unreferenced_findings_still_fail():
    factual = '{"kind": "factual", "answer": "Application 19 scored 80 points.", "reference_ids": []}'
    with pytest.raises(staff_assistant.AnswerValidationError):  # figures without a tool: possible invention
        staff_assistant.validate_answer(factual, set(), consulted=False)
    with pytest.raises(staff_assistant.AnswerValidationError):  # tools ran, so claims must cite them
        staff_assistant.validate_answer(factual.replace("Application 19 scored 80 points.", "The candidate looks strong."), set())


def test_agent_collects_proposals_without_exposing_parameters():
    requests, recorder = [], Recorder()
    proposal = {"tool": "record_decision", "vacancy_id": 1, "application_id": 7, "title": "Record decision",
        "subject": "Application 7 · Engineer", "details": [], "note": "Saves a staff decision.",
        "params": {"review_context": {"secret": "frozen"}}, "defaults": {"outcome": None, "remark": None},
        "url": "/staff/resumes?vacancy_id=1"}

    def respond(request):
        body = json.loads(request.content)
        requests.append(body)
        names = {t["function"]["name"] for t in body["tools"]}
        if len(requests) == 1:
            assert set(ACTION_CONTRACTS) <= names and "compare_applications" in names
            calls = [{"id": "propose-1", "type": "function",
                "function": {"name": "record_decision", "arguments": json.dumps({"application_id": 7})}}]
        else:
            tool_message = body["messages"][-1]
            assert tool_message["role"] == "tool" and "frozen" not in tool_message["content"]
            calls = [{"id": "answer", "type": "function", "function": {"name": "submit_staff_answer",
                "arguments": json.dumps({"kind": "factual", "answer": "A decision card for **Application 7** is ready below.",
                    "reference_ids": ["application:7"]})}}]
        return httpx.Response(200, json={"id": f"r{len(requests)}", "model": "mock",
            "choices": [{"finish_reason": "tool_calls", "message": {"content": None, "tool_calls": calls}}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}})

    def execute(name, args):
        assert name == "record_decision" and args["application_id"] == 7 and args.get("outcome") is None
        return {"data": {"status": "awaiting_staff_confirmation"}, "proposal": dict(proposal),
            "references": [{"id": "application:7", "vacancy_id": 1, "label": "Application 7", "url": "/staff/resumes?vacancy_id=1"}]}

    provider = AlibabaProvider(Settings(_env_file=None, llm_api_key="synthetic"), transport=httpx.MockTransport(respond))
    result = staff_assistant.run(context(recorder), snapshot(), [{"role": "user", "content": "Decide on 7"}], execute, provider=provider)
    assert len(result["actions"]) == 1 and result["actions"][0]["params"] == proposal["params"]


@pytest.mark.parametrize("tool,task,data,screening,expected", [
    ("draft_interview_questions", "interview.generate",
     {"proposal": {"questions": [{"question": "Walk me through a pipeline you built.", "topic": "Pipelines"}]}}, None,
     {"questions": [{"question": "Walk me through a pipeline you built.", "topic": "Pipelines"}]}),
    ("revise_vacancy_draft", "vacancy.revise",
     {"proposal": {"title": "Junior Data Engineer", "about_role": "Build pipelines.", "responsibilities": ["a", "b", "c", "d"], "essential_requirements": ["SQL"]}}, None,
     {"vacancy": {"title": "Junior Data Engineer", "about": "Build pipelines.", "responsibilities": ["a", "b", "c"], "requirements": ["SQL"],
                  "responsibility_count": 4, "requirement_count": 1}}),
    ("reassess_matching", "resume.recommend",
     {"output": {"category": "priority_review", "rationale": "Strong pipeline evidence.", "strengths": [{}, {}], "gaps": [{}]}}, None,
     {"recommendation": {"category": "priority_review", "rationale": "Strong pipeline evidence.", "strengths": 2, "gaps": 1}}),
    ("reassess_matching", "resume.match", {}, {"status": "complete", "final_total": "72.50", "earned_points": "72.50", "assessed_weight": "100.00", "criteria": [{}, {}]},
     {"matching": {"status": "complete", "final_total": "72.50", "earned_points": "72.50", "assessed_weight": "100.00", "criteria": 2}}),
])
def test_finished_job_outcome_is_summarised_for_each_card(monkeypatch, tool, task, data, screening, expected):
    from types import SimpleNamespace
    from app.services import matching
    monkeypatch.setattr(assistant_actions.job_store, "result", lambda db, job_id: SimpleNamespace(data=data))
    monkeypatch.setattr(matching.store, "result", lambda db, job_id: SimpleNamespace(calculation=screening) if screening else None)
    row, job = SimpleNamespace(tool=tool), SimpleNamespace(id=1, task_type=task)
    assert assistant_actions.job_outcome(None, row, job) == expected


def test_potential_candidate_cards_open_the_administration_results_tab():
    from types import SimpleNamespace
    from app.schemas.assistant import ActionProposal
    target = "/admin/vacancies/19?tab=potential"
    row = lambda url, vacancy=19: SimpleNamespace(tool="find_potential_candidates", application_id=None, vacancy_id=vacancy,
        proposal={"url": url, "params": {"configuration_id": 7}})
    # Cards saved while they opened the vacancy studio are upgraded; current cards keep their link.
    for url in ["/staff/vacancies?id=19", "/staff/vacancies?id=19&version=7&tab=potential", target]:
        assert assistant_actions.link(row(url)) == target
    assert assistant_actions.link(row("/staff/vacancies?id=190", 19)) == "/staff/vacancies?id=190"
    other = SimpleNamespace(tool="start_salary_research", application_id=None, vacancy_id=19, proposal={"url": "/staff/vacancies?id=19", "params": {}})
    assert assistant_actions.link(other) == "/staff/vacancies?id=19"
    base = dict(tool="find_potential_candidates", vacancy_id=19, title="Find potential candidates", subject="Role",
        note="Note", params={}, defaults={})
    assert ActionProposal(**base, url=target).url == target
    for bad in ["/admin/vacancies/19", "/admin/users", "/admin/vacancies/19?tab=preview", "https://x.test/staff"]:
        with pytest.raises(ValueError):
            ActionProposal(**base, url=bad)


def test_salary_research_for_a_role_title_without_a_vacancy(harness, monkeypatch):
    """Staff may ask about any role title; the card researches the public market without a vacancy."""
    from pydantic import SecretStr, ValidationError
    from app.schemas.assistant import SalaryResearchInput
    from app.schemas.salary import MarketSnapshot
    from app.services import salary
    h = harness
    monkeypatch.setattr(recruitment_pipeline, "enabled", lambda: False)
    quiet(monkeypatch)
    _, _, head, worker, _ = setup(h, monkeypatch)
    h.settings.tavily_api_key = SecretStr("synthetic-tavily")
    for module in (assistant_actions, salary):
        monkeypatch.setattr(module, "get_settings", lambda: h.settings)
        monkeypatch.setattr(module, "configured", lambda settings: True)
    with pytest.raises(ValidationError):
        SalaryResearchInput()
    with pytest.raises(ValidationError):
        SalaryResearchInput(vacancy_id=1, role_title="AI Engineer")
    row, _ = card(h, h.users["hr"], SalaryResearchInput(role_title="AI  Engineer", seniority="senior", experience_min=3, experience_max=5),
        "start_salary_research")
    assert row.vacancy_id is None and row.proposal["params"]["role"] == {"title": "AI Engineer", "seniority": "senior",
        "location": "Malaysia", "employment_type": "full_time", "work_mode": None}
    url = f"/staff/assistant/actions/{row.id}"
    shown = h.client.get(url).json()
    assert shown["url"] is None and shown["subject"] == "Senior AI Engineer · Malaysia" and shown["progress"] is None
    assert shown["defaults"] == {"experience_min": 3, "experience_max": 5, "currency": "MYR", "period": "month"}
    response = h.client.post(url + "/confirm", headers=head, json={"edits": shown["defaults"]})
    assert response.status_code == 200, response.text
    job = h.db.get(ProcessingJob, response.json()["result"]["job_id"])
    assert job.task_type == "salary.market" and job.vacancy_id is None and job.application_id is None
    snapshot = MarketSnapshot.model_validate(job.payload)
    assert snapshot.configuration_id is None and snapshot.queries[0].startswith("AI Engineer senior 3-5 years experience Malaysia full_time MYR")
    assert h.client.post(url + "/confirm", headers=head, json={"edits": shown["defaults"]}).json()["result"]["job_id"] == job.id
    # A second market card is refused while one search runs.
    with pytest.raises(assistant_actions.Unavailable):
        assistant_actions.propose(h.db, h.users["hr"].id, "start_salary_research", SalaryResearchInput(role_title="Data Analyst"))
    # The worker finishes it like vacancy research (no sources -> no range) without a vacancy or saved research row.
    lease = jobs.claim(h.db, worker); h.db.commit()
    assert lease.job_id == job.id
    result = {"configuration_id": None, "source_revision": None, "as_of": snapshot.as_of, "sources": [], "calculation": {},
        "interpretation": {"proposal": {"status": "insufficient_evidence", "minimum": None, "maximum": None, "currency": "MYR",
            "period": "month", "source_ids": [], "rationale": "No usable search sources were returned."},
            "evidence": [], "summary": "No accessible public salary evidence was returned.", "limitations": []}}
    assert jobs.complete(h.db, lease, result); h.db.commit()
    progress = h.client.get(url).json()["progress"]
    assert progress["status"] == "succeeded" and progress["salary"]["market"] is True and progress["salary"]["status"] == "insufficient_evidence"
    assert h.client.get(f"/staff/jobs/{job.id}").json()["task_type"] == "salary.market"
    h.login("carol")
    assert h.client.get(url).status_code in {403, 404}
    assert h.client.get(f"/staff/jobs/{job.id}").status_code in {403, 404}
