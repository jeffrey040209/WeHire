"""Technical interview question bank: one AI call per level from its criteria, staff edits, and the prep sheet."""
import json
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.agents import interview_questions as agent
from app.agents.model_client import ProviderError
from app.models import InterviewCompetencies, InterviewQuestionBank, ProcessingJob, ScreeningCriterion, VacancyConfiguration
from app.prompts.interview_questions import SYSTEM_PROMPT
from app.schemas.interview_questions import BankEdit, MAX_WRITE, Question, QuestionsSnapshot, WriteRequest, batches, default_difficulty
from app.services import interview_questions as service, jobs, vacancies
from test_auth import ORIGIN, harness  # noqa: F401  (pytest fixture)
from test_vacancies import approve, created


class Context:
    llm_recorder = None

    def check(self):
        pass


class Provider:
    def __init__(self, *replies):
        self.replies, self.messages = list(replies), []

    def generate(self, snap, messages, ctx):
        self.messages.append(messages)
        return self.replies.pop(0)


CRITERIA = [{"name": "Workflow automation", "description": "Turns manual steps into automations.", "weight": 30},
    {"name": "API integration", "description": "Connects systems with APIs and webhooks.", "weight": 25},
    {"name": "Python fundamentals", "description": "Writes small scripts.", "weight": 20}]


def snapshot(**changes):
    values = dict(vacancy_id=7, bank_id=11, configuration_id=3, source_revision=2, role_title="Solutions Engineer (AI & Automation)",
        level="junior", years="0 to 2 years", jd="Build AI automations for clients.", responsibilities="Integrate CRM APIs with n8n.",
        coding_language="Python", coding_difficulty="easy", criteria=CRITERIA, count=3, coding=True,
        model="test-model", base_url="https://llm.example.com", temperature=0.2, max_tokens=4000, timeout_seconds=120)
    return QuestionsSnapshot.model_validate({**values, **changes})


SOLUTION = "def total_completed(orders):\n    return sum(o.get(\"amount\", 0) for o in orders if o.get(\"status\") == \"completed\")"


def drafted(text, skill="Workflow automation", kind="scenario", levels=4, solution=None):
    return {"skill": skill, "type": kind, "question": text, "answer": "Trigger on new email, parse it, write a row, alert on errors.",
        "solution": SOLUTION if solution is None and kind == "coding" else solution or "",
        "key_points": ["Trigger", "Parsing", "Error alerts"], "answer_levels": [f"Level {n}" for n in range(1, levels + 1)],
        "red_flags": ["No error handling"], "follow_ups": ["How would you test it before going live?"]}


def reply(*items):
    return json.dumps({"questions": [drafted(*item) if isinstance(item, tuple) else drafted(item) for item in items]})


def test_agent_writes_one_levels_questions_from_the_roles_scorecard_criteria():
    provider = Provider(reply(("How would you automate leave requests from email?", "Workflow automation"),
        ("how would you automate LEAVE requests from email?", "Workflow automation"),
        ("Write a function that removes duplicate emails from a list.", "Python fundamentals", "coding"),
        ("Write a function that counts words.", "Python fundamentals", "coding"),
        ("A webhook stops firing. How do you find out why?", "API integration", "debugging"),
        ("Explain what a REST API is.", "API integration", "concept")))
    result = agent.run(Context(), snapshot(), provider=provider)
    # Repeats and a second coding question are dropped, then the count asked for is kept.
    assert [(q["type"], q["skill"]) for q in result["output"]["questions"]] == [("scenario", "Workflow automation"),
        ("coding", "Python fundamentals"), ("debugging", "API integration")]
    user = provider.messages[0][1]["content"]
    assert all(c["name"] in user for c in CRITERIA) and '"weight": 30' in user and '"count": 3' in user and '"coding": true' in user and "0 to 2 years" in user
    # Staff's coding language goes with the request; the model gets no tech stack.
    assert '"coding_language": "Python"' in user and "tech_stack" not in user
    # The difficulty staff chose for this level goes with the request, with a rubric for each one in the system prompt.
    assert '"coding_difficulty": "easy"' in user
    assert all(rule in SYSTEM_PROMPT for rule in ("must match request.coding_difficulty exactly", "- easy (about 10 minutes",
        "- medium (about 15 to 20 minutes", "- hard (about 25 to 30 minutes", "time complexity"))
    # Questions test the concept, not one product: a candidate who knows an alternative is not marked down.
    assert all(rule in SYSTEM_PROMPT for rule in ("Stay tool-neutral", "Never name a specific", "earns the same credit",
        "never the name of a particular product", "is never a red flag", "only that language and its standard library"))
    assert "make exactly one of the questions a coding question" in SYSTEM_PROMPT and "highest-weighted technical criteria" in SYSTEM_PROMPT and "Nothing about age, health, family" in SYSTEM_PROMPT


def test_a_large_write_runs_in_batches_that_never_repeat_earlier_questions():
    first = [(f"How would you automate the task number {n}?", f"Skill {n}") for n in range(7)] + [("Write a function that removes duplicates.", "Python fundamentals", "coding")]
    # The second batch repeats a first-batch question and adds a coding question: both are dropped.
    second = [("How would you automate the task number 0?", "Skill 0"), ("Explain what an idempotent API call is.", "API design", "concept"),
        ("Write another function that sums a list.", "Python fundamentals", "coding"), ("A sync job runs twice. How do you find out why?", "Debugging", "debugging")]
    provider = Provider(reply(*first), reply(*second))
    result = agent.run(Context(), snapshot(count=10), provider=provider)
    questions = result["output"]["questions"]
    assert len(questions) == 10 and result["model_calls"] == 2 and sum(q["type"] == "coding" for q in questions) == 1
    assert len({q["question"].casefold() for q in questions}) == 10
    one, two = (m[1]["content"] for m in provider.messages)
    assert '"count": 8' in one and '"coding": true' in one and '"written": null' in one
    assert '"count": 2' in two and '"coding": false' in two and '"coding_language": null' in two and "How would you automate the task number 6?" in two
    assert "request.written" in SYSTEM_PROMPT and "never repeat or reword those questions" in SYSTEM_PROMPT
    assert MAX_WRITE == 30 and batches(30) == 4 and WriteRequest(level="junior", count=30).count == 30
    # A batched write gets the run time of one job per batch.
    settings = SimpleNamespace(job_max_runtime_seconds=180)
    assert jobs.runtime_seconds(SimpleNamespace(task_type=service.TASK, payload={"count": 30}), settings) == 720
    assert jobs.runtime_seconds(SimpleNamespace(task_type=service.TASK, payload={"count": 3}), settings) == 180
    assert jobs.runtime_seconds(SimpleNamespace(task_type="scorecard.generate", payload={}), settings) == 180


def test_coding_difficulty_defaults_by_level_and_is_not_sent_without_a_coding_question():
    assert [default_difficulty(level) for level in ("intern", "junior", "senior", "lead", "manager", "")] == [
        "easy", "easy", "medium", "hard", "hard", "medium"]
    with pytest.raises(ValidationError):
        WriteRequest(level="junior", coding_difficulty="extreme")
    assert snapshot(coding_difficulty="").coding_difficulty == ""   # jobs queued before difficulties existed
    provider = Provider(reply(("How would you automate leave requests?", "Workflow automation"),
        ("A webhook stops firing. How do you find out why?", "API integration", "debugging")))
    agent.run(Context(), snapshot(count=2, coding=False, coding_difficulty="hard"), provider=provider)
    assert '"coding_difficulty": null' in provider.messages[0][1]["content"]


def test_no_coding_question_when_staff_turn_it_off_and_too_few_fails():
    items = [("Write a function that removes duplicates.", "Python fundamentals", "coding"), "Question number one?", "Question number two?"]
    with pytest.raises(ValueError):
        agent.distinct(agent.QuestionsOutput.model_validate_json(reply(*items)), 3, coding=False)
    kept = agent.distinct(agent.QuestionsOutput.model_validate_json(reply(*items)), 2, coding=False)
    # With coding off, a saved coding language is not sent.
    provider = Provider(reply("Question number one?", "Question number two?"))
    agent.run(Context(), snapshot(count=2, coding=False), provider=provider)
    assert '"coding_language": null' in provider.messages[0][1]["content"]
    assert [q.type for q in kept.questions] == ["scenario", "scenario"]


def test_every_question_needs_four_answer_levels_or_the_reply_is_retried_then_fails():
    three_levels = json.dumps({"questions": [drafted(f"Question number {n}?", levels=3) for n in range(3)]})
    provider = Provider(three_levels, reply("Question number one?", "Question number one?", "Question number two?"))
    with pytest.raises(ProviderError):
        agent.run(Context(), snapshot(), provider=provider)
    assert len(provider.messages) == 2


def test_finish_labels_questions_with_their_skill_and_keeps_staff_questions():
    staff = {"key": "own12345", "skill": "n8n", "type": "experience", "question": "Tell me about your n8n work.", "source": "staff"}
    bank = SimpleNamespace(id=11, vacancy_id=7, job_id=40, questions=[{"key": "ai123456", "question": "Old AI question", "source": "ai"}, staff], revision=2)

    class Db:
        def get(self, model, ident, with_for_update=False):
            return bank if ident == 11 else None

        def scalars(self, query):  # no interview of the vacancy has started
            return []
    snap = snapshot()
    job = SimpleNamespace(id=40, vacancy_id=7, payload=snap.model_dump(mode="json"))
    raw = agent.run(Context(), snap, provider=Provider(reply(("First question here?", "Workflow automation"),
        ("Second question here?", "API integration"), ("Write a function that sums a list.", "Python", "coding"))))
    service.finish(Db(), job, raw)
    assert [(q["question"], q["skill"], q["source"]) for q in bank.questions] == [("First question here?", "Workflow automation", "ai"),
        ("Second question here?", "API integration", "ai"), ("Write a function that sums a list.", "Python", "ai"), ("Tell me about your n8n work.", "n8n", "staff")]
    assert bank.revision == 3 and len(bank.questions[0]["answer_levels"]) == 4
    assert bank.questions[2]["solution"] == SOLUTION and bank.questions[0]["solution"] == ""
    bank.job_id = 41
    with pytest.raises(ValueError):
        service.finish(Db(), job, raw)


def test_coding_solution_is_code_on_its_own_lines_and_a_flattened_one_is_retried():
    flat = "def process_orders(orders): total = 0 for order in orders: if order.get('status') == 'success': total += order['amount'] return total"
    provider = Provider(reply(("Write a function that sums completed orders.", "Python", "coding", 4, flat), "Question number one?", "Question number two?"),
        reply(("Write a function that sums completed orders.", "Python", "coding", 4, "\n\tdef f(xs):  \n\t\treturn sum(xs)\n\n"),
            ("Question number one?", "API integration", "scenario", 4, "print('stray code')"), "Question number two?"))
    out = agent.QuestionsOutput.model_validate(agent.run(Context(), snapshot(), provider=provider)["output"])
    assert len(provider.messages) == 2
    assert out.questions[0].solution == "def f(xs):\n        return sum(xs)" and out.questions[1].solution == ""
    with pytest.raises(ValidationError):
        agent.QuestionsOutput.model_validate_json(reply(("Write a function that sums a list.", "Python", "coding", 4, "")))
    # Staff's coding language decides the coding question's language only; code goes only in solution.
    assert "when request.coding_language is given, staff chose it" in SYSTEM_PROMPT and "the code itself goes in solution" in SYSTEM_PROMPT
    assert "it never changes which skills the other questions test" in SYSTEM_PROMPT and "tech stack" not in SYSTEM_PROMPT.lower()


def test_question_shape():
    assert Question.model_validate({"question": "Write a query.", "solution": "\nSELECT name\n  FROM users  \n\n"}).solution == "SELECT name\n  FROM users"
    assert Question.model_validate({"question": "  def add(a, b):   \n    return a + b  "}).question == "def add(a, b):\n    return a + b"
    with pytest.raises(ValidationError):
        Question.model_validate({"question": "What is RAG?", "answer_levels": ["a", "b"]})
    with pytest.raises(ValidationError):
        BankEdit.model_validate({"revision": 0, "questions": [{"question": f"Question {n}?"} for n in range(41)]})
    assert WriteRequest.model_validate({}).count == 3 and WriteRequest.model_validate({}).coding is True
    with pytest.raises(ValidationError):
        WriteRequest.model_validate({"count": 31})


def test_years_of_a_level():
    config = SimpleNamespace(levels=[{"level": "junior", "min_years": 0, "max_years": 2}, {"level": "senior", "min_years": 2, "max_years": None}],
        min_experience_years=None)
    assert service._years(config, "junior") == "0 to 2 years" and service._years(config, "senior") == "2+ years"
    assert service._years(SimpleNamespace(levels=[], min_experience_years=3), "") == "3+ years"
    assert service._years(SimpleNamespace(levels=[], min_experience_years=None), "") == ""


# ---------- through the API, on both database backends ----------



def signed_in(h):
    assert h.login(who="hr").status_code == 200
    return {"Origin": ORIGIN, "X-CSRF-Token": h.client.get("/auth/csrf").json()["csrf_token"]}


QUESTION = {"type": "scenario", "question": "How would you automate leave requests?", "answer": "Trigger, parse, write, alert.",
    "key_points": ["Trigger"], "answer_levels": ["Weak", "Partial", "Good", "Excellent"], "red_flags": [], "follow_ups": []}


def test_staff_edit_a_levels_questions_and_ai_writing_needs_an_approved_role(harness):
    h = harness
    headers = signed_in(h)
    vacancy = h.vacancies[0]
    url = f"/staff/vacancies/{vacancy.id}/interview-questions"
    first = h.client.get(url).json()
    assert first["banks"] == [{"level": "", "questions": [], "revision": 0, "coding_language": "", "coding_difficulty": "medium", "job": None}] and first["can_write"] is False

    questions = [{**QUESTION, "skill": "Workflow automation"}, {**QUESTION, "question": "What is a webhook?"}]
    saved = h.client.put(url, json={"level": "", "revision": 0, "questions": questions}, headers=headers)
    assert saved.status_code == 200, saved.text
    bank = saved.json()["banks"][0]
    assert bank["revision"] == 1 and [q["skill"] for q in bank["questions"]] == ["Workflow automation", ""]
    assert bank["questions"][0]["source"] == "staff" and len(bank["questions"][0]["key"]) == 8
    assert h.client.put(url, json={"level": "", "revision": 0, "questions": []}, headers=headers).status_code == 409
    assert h.client.put(url, json={"level": "senior", "revision": 0, "questions": []}, headers=headers).status_code == 422
    twice = {"level": "", "revision": 1, "questions": [QUESTION, QUESTION]}
    assert h.client.put(url, json=twice, headers=headers).status_code == 422
    refused = h.client.post(f"{url}/write", json={"level": ""}, headers={**headers, "Idempotency-Key": "write-key-0001"})
    assert refused.status_code == 409 and "Approve the role configuration" in refused.json()["detail"]


def test_question_bank_lists_open_vacancies_with_their_question_counts(harness):
    h = harness
    headers = signed_in(h)
    vacancy = h.vacancies[0]
    listed = lambda: {v["id"]: v for v in h.client.get("/staff/question-bank").json()["vacancies"]}
    before = listed()[vacancy.id]
    assert before["technical"] == 0 and before["behavioural"] == len(service.setup.company_defaults(h.db)) > 0
    saved = h.client.put(f"/staff/vacancies/{vacancy.id}/interview-questions", headers=headers,
                         json={"level": "", "revision": 0, "questions": [QUESTION, {**QUESTION, "question": "What is a webhook?"}]})
    assert saved.status_code == 200, saved.text
    assert listed()[vacancy.id]["technical"] == 2

    h.db.get(type(vacancy), vacancy.id).status = "archived"
    h.db.commit()
    assert vacancy.id not in listed()


def test_questions_written_for_removed_technical_criteria_are_labelled_with_their_name(harness):
    h = harness
    signed_in(h)
    vacancy = h.vacancies[0]
    h.db.add(InterviewCompetencies(vacancy_id=vacancy.id, technical=[{"key": "aaaa1111", "level": "", "name": "API integration"}],
        competencies=[], status="draft", revision=1))
    h.db.add(InterviewQuestionBank(vacancy_id=vacancy.id, level="", revision=1,
        questions=[{"key": "q1234567", "criterion_key": "aaaa1111", "type": "concept", "question": "What is a webhook?", "source": "ai"}]))
    h.db.commit()
    question = h.client.get(f"/staff/vacancies/{vacancy.id}/interview-questions").json()["banks"][0]["questions"][0]
    assert question["skill"] == "API integration" and "criterion_key" not in question
    assert [q["topic"] for q in service.for_prep(h.db, vacancy.id)] == ["API integration"]


def test_ai_writes_a_levels_questions_from_the_approved_scorecard_and_the_prep_sheet_reads_them(harness, monkeypatch):
    h = harness
    headers = signed_in(h)
    vacancy = h.vacancies[0]
    config = VacancyConfiguration(vacancy_id=vacancy.id, version=1, revision=1, status="approved", title="Solutions Engineer",
        jd="Build automations.", responsibilities="Integrate CRM APIs with n8n.", approved_by=h.users["hr"].id,
        approved_at=datetime.now(UTC), levels=[{"level": "junior", "min_years": 0, "max_years": 2}, {"level": "senior", "min_years": 2}])
    h.db.add(config)
    h.db.flush()
    for position, (level, name, weight) in enumerate([("junior", "Python fundamentals", 20), ("junior", "Workflow automation", 40),
            ("senior", "Automation architecture", 50)]):
        h.db.add(ScreeningCriterion(configuration_id=config.id, position=position, name=name, description=f"{name} at {level} depth.",
            weight=weight, level=level))
    h.db.commit()
    monkeypatch.setattr(service, "configured", lambda settings: True)
    url = f"/staff/vacancies/{vacancy.id}/interview-questions"

    written = h.client.post(f"{url}/write", json={"level": "junior", "count": 2, "coding": True}, headers={**headers, "Idempotency-Key": "write-key-0002"})
    assert written.status_code == 202, written.text
    banks = {b["level"]: b for b in written.json()["banks"]}
    assert banks["junior"]["job"]["status"] == "queued" and banks["senior"]["job"] is None
    job = h.db.get(ProcessingJob, banks["junior"]["job"]["id"])
    snap = QuestionsSnapshot.model_validate(job.payload)
    assert snap.level == "junior" and snap.years == "0 to 2 years" and snap.count == 2 and snap.coding is True and snap.coding_language == "" and snap.tech_stack == ""
    # Until staff choose, juniors get easy coding questions and seniors medium ones.
    assert snap.coding_difficulty == "easy" and banks["senior"]["coding_difficulty"] == "medium"
    # The level's approved scorecard criteria, heaviest first.
    assert [(c.name, c.weight) for c in snap.criteria] == [("Workflow automation", 40), ("Python fundamentals", 20)]
    assert service.scope_valid(h.db, job)
    again = h.client.post(f"{url}/write", json={"level": "junior"}, headers={**headers, "Idempotency-Key": "write-key-0003"})
    assert {b["level"]: b for b in again.json()["banks"]}["junior"]["job"]["id"] == job.id

    raw = agent.run(Context(), snap, provider=Provider(reply(("How would you automate a report?", "Workflow automation"),
        ("Write a function that sums a list.", "Python", "coding"))))
    service.finish(h.db, job, raw)
    h.db.commit()
    assert len(h.db.get(InterviewQuestionBank, snap.bank_id).questions) == 2
    job.status = "succeeded"; h.db.commit()
    # Staff choose hard for the junior level: it is saved, and later writes use it without sending it again.
    hard = h.client.post(f"{url}/write", json={"level": "junior", "coding_difficulty": "hard"}, headers={**headers, "Idempotency-Key": "write-key-0004"})
    assert {b["level"]: b for b in hard.json()["banks"]}["junior"]["coding_difficulty"] == "hard"
    harder = h.db.get(ProcessingJob, {b["level"]: b for b in hard.json()["banks"]}["junior"]["job"]["id"])
    assert QuestionsSnapshot.model_validate(harder.payload).coding_difficulty == "hard"
    harder.status = "succeeded"; h.db.commit()
    later = h.client.post(f"{url}/write", json={"level": "junior"}, headers={**headers, "Idempotency-Key": "write-key-0005"})
    latest = h.db.get(ProcessingJob, {b["level"]: b for b in later.json()["banks"]}["junior"]["job"]["id"])
    assert QuestionsSnapshot.model_validate(latest.payload).coding_difficulty == "hard"
    harder.status = latest.status = "succeeded"; h.db.commit()
    prep = service.for_prep(h.db, vacancy.id)
    assert [(q["level"], q["topic"], q["type"]) for q in prep] == [("junior", "Workflow automation", "scenario"), ("junior", "Python", "coding")]
    assert prep[0]["look_for"] == ["Trigger", "Parsing", "Error alerts"] and len(prep[0]["answer_levels"]) == 4

    # Each level has its own coding language: writing Senior in SQL saves it for Senior only, and staff can set
    # Junior's while saving its questions.
    senior = h.client.post(f"{url}/write", json={"level": "senior", "coding_language": "  SQL "}, headers={**headers, "Idempotency-Key": "write-key-0004"})
    assert senior.status_code == 202, senior.text
    banks = {b["level"]: b for b in senior.json()["banks"]}
    assert banks["senior"]["coding_language"] == "SQL" and banks["junior"]["coding_language"] == ""
    assert QuestionsSnapshot.model_validate(h.db.get(ProcessingJob, banks["senior"]["job"]["id"]).payload).coding_language == "SQL"
    junior = banks["junior"]
    job.status = "succeeded"  # as the worker marks it after finish
    h.db.commit()
    saved = h.client.put(url, json={"level": "junior", "revision": junior["revision"], "questions": junior["questions"], "coding_language": "PHP"},
        headers=headers)
    assert saved.status_code == 200, saved.text
    banks = {b["level"]: b for b in saved.json()["banks"]}
    assert banks["junior"]["coding_language"] == "PHP" and banks["senior"]["coding_language"] == "SQL"
    assert len(banks["junior"]["questions"]) == 2
    too_long = h.client.post(f"{url}/write", json={"level": "junior", "coding_language": "x" * 101}, headers={**headers, "Idempotency-Key": "write-key-0005"})
    assert too_long.status_code == 422


def test_approval_writes_questions_only_for_levels_that_have_none(harness, monkeypatch):
    h = harness
    vacancy = h.vacancies[0]
    config = VacancyConfiguration(vacancy_id=vacancy.id, version=1, revision=1, status="approved", title="Solutions Engineer",
        jd="Build automations.", responsibilities="Integrate CRM APIs.", approved_by=h.users["hr"].id, approved_at=datetime.now(UTC),
        levels=[{"level": "junior", "min_years": 0, "max_years": 2}, {"level": "senior", "min_years": 2}])
    h.db.add(config)
    # Staff already wrote the senior questions: approval must not replace them.
    h.db.add(InterviewQuestionBank(vacancy_id=vacancy.id, level="senior", revision=1, questions=[{**QUESTION, "key": "q1234567", "source": "staff"}]))
    h.db.commit()
    hr = h.users["hr"].id

    monkeypatch.setattr(service, "configured", lambda settings: False)
    assert service.on_approval(h.db, vacancy, config, hr) == []   # no model: nothing queued, approval goes on

    monkeypatch.setattr(service, "configured", lambda settings: True)
    queued = service.on_approval(h.db, vacancy, config, hr)
    h.db.commit()
    assert len(queued) == 1
    job = h.db.get(ProcessingJob, queued[0])
    snap = QuestionsSnapshot.model_validate(job.payload)
    # The Interview tab's defaults: 3 questions, coding allowed, the level's coding language (any).
    assert job.task_type == service.TASK and job.status == "queued" and job.requested_by_id == hr
    assert (snap.level, snap.count, snap.coding, snap.coding_language, snap.coding_difficulty) == ("junior", 3, True, "", "easy")
    assert service.scope_valid(h.db, job)
    # Approving again while it runs, or once it has questions, queues nothing more.
    assert service.on_approval(h.db, vacancy, config, hr) == []
    job.status = "succeeded"
    h.db.get(InterviewQuestionBank, snap.bank_id).questions = [{**QUESTION, "key": "q7654321", "source": "ai"}]
    h.db.commit()
    assert service.on_approval(h.db, vacancy, config, hr) == []


def test_approving_a_version_writes_the_interview_questions_when_automation_is_on(harness, monkeypatch):
    h = harness
    vacancy, version, head = created(h, with_scorecard=True)
    monkeypatch.setattr(service, "configured", lambda settings: True)
    monkeypatch.setattr(vacancies.recruitment_pipeline, "on_approval", lambda *args, **kwargs: None)
    monkeypatch.setattr(vacancies.recruitment_pipeline, "enabled", lambda: True)
    assert approve(h, vacancy, version, head).status_code == 200
    jobs = h.db.scalars(select(ProcessingJob).where(ProcessingJob.vacancy_id == vacancy["id"], ProcessingJob.task_type == service.TASK)).all()
    assert len(jobs) == 1 and jobs[0].payload["level"]
