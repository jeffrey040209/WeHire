"""Built-in timed IQ test: server clock, server-only answer key, weighted score and final results."""
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
import pytest
from sqlalchemy import func, select
from test_auth import harness, ORIGIN  # noqa: F401
from test_documents import setup
from test_assessments import picture
from test_vacancies import headers
from test_candidate_vacancies_postgresql import prepare
from test_jobs_postgresql import queue  # noqa: F401
from test_admin_concurrency import isolated_admin_engine  # noqa: F401
from app.models import Administrator, User
from app.models.iq import BuiltinIqDraft, BuiltinIqSubmission
from app.schemas.iq import IqAnswersInput, IqStartInput
from app.services import iq_test as service, assessments, candidate_vacancies, documents
from app.services.assessment_images import validate

QID = "wehire-iq-1"


class Clock:
    def __init__(self):
        self.value = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)

    def __call__(self, db):
        return self.value

    def advance(self, seconds):
        self.value += timedelta(seconds=seconds)


@pytest.fixture
def clock(monkeypatch):
    value = Clock()
    monkeypatch.setattr(service, "now", value)
    return value


def correct(*numbers):
    key = service.answer_key()
    return [{"question": n, "choice": key[n]} for n in numbers]


def path(app_id):
    return f"/applications/{app_id}/iq-test"


def start(h, app_id, head, questionnaire_id=QID):
    return h.client.post(path(app_id) + "/attempt", headers=head, json={"questionnaire_id": questionnaire_id})


def save(h, app_id, head, answers, questionnaire_id=QID):
    return h.client.put(path(app_id) + "/attempt/answers", headers=head, json={"questionnaire_id": questionnaire_id, "answers": answers})


def submit(h, app_id, head, answers, key="builtin-iq-first", questionnaire_id=QID):
    return h.client.post(path(app_id) + "/submissions", headers={**head, "Idempotency-Key": key},
        json={"questionnaire_id": questionnaire_id, "answers": answers})


def test_answer_key_and_questionnaire_are_consistent():
    definition = service.definition()
    assert len(definition["questions"]) == 35 and definition["time_limit_seconds"] == 1500
    assert sum(q["points"] for q in definition["questions"]) == 80
    assert [q["points"] for q in definition["questions"][::5]] == [1, 1, 2, 2, 3, 3, 4]
    assert len(service.answer_key()) == 35 and service.answer_key()[33] == 4  # Q33 is E
    assert all(set(q) == {"question", "points"} for q in definition["questions"])


@pytest.mark.parametrize("numbers,points,iq,pct", [
    (range(1, 36), 80, 145, 99.9), ((), 0, 55, 0.1), (range(1, 21), 30, 89, 23.2), (range(1, 26), 45, 106, 65.5)])
def test_weighted_linear_score(numbers, points, iq, pct):
    result = service.score(correct(*numbers), timed_out=False, seconds=600)
    assert (result["score"], result["iq"], result["percentile"]) == (points, iq, pct)
    assert result["max_score"] == 80 and result["method"] == "wehire-iq-linear-1"
    assert service.percentile(97) == 42.1


def test_wrong_and_missing_answers_score_zero():
    key = service.answer_key()
    result = service.score([{"question": 1, "choice": (key[1] + 1) % 6}, *correct(2)], timed_out=False, seconds=60)
    assert result["correct"] == 1 and result["answered"] == 2 and result["score"] == 1
    assert result["marks"][0] == {"question": 1, "answered": True, "correct": False}
    assert result["marks"][2] == {"question": 3, "answered": False, "correct": False}


def test_start_resume_submit_and_final(harness, monkeypatch, clock):
    h = harness; app, _, head = setup(h, monkeypatch)
    view = h.client.get(path(app.id)).json()
    assert view["can_submit"] and view["attempt"] is None and view["submission"] is None
    assert all("answer" not in q for q in view["questionnaire"]["questions"])
    assert save(h, app.id, head, correct(1)).status_code == 409  # not started
    assert submit(h, app.id, head, correct(1)).status_code == 409
    started = start(h, app.id, head); assert started.status_code == 200, started.text
    assert started.json()["attempt"]["remaining_seconds"] == 1500
    clock.advance(300)
    assert start(h, app.id, head).json()["attempt"]["remaining_seconds"] == 1200  # restart keeps the clock
    saved = save(h, app.id, head, list(reversed(correct(1, 2, 3))))
    assert saved.status_code == 200 and [a["question"] for a in saved.json()["answers"]] == [1, 2, 3]
    assert h.client.get(path(app.id)).json()["attempt"]["answers"] == saved.json()["answers"]
    done = submit(h, app.id, head, correct(*range(1, 21)))
    assert done.status_code == 201, done.text
    value = done.json(); result = value["submission"]["result"]
    assert not value["can_submit"] and value["attempt"] is None
    assert (result["iq"], result["score"], result["correct"], result["timed_out"]) == (89, 30, 20, False)
    assert result["duration_seconds"] == 300 and "marks" not in value["submission"]
    assert submit(h, app.id, head, correct(1), key="builtin-iq-first").status_code == 200  # replay
    assert submit(h, app.id, head, correct(1), key="another-iq-key").status_code == 409
    assert start(h, app.id, head).status_code == 409
    assert save(h, app.id, head, correct(1)).status_code == 409
    assert h.db.scalar(select(BuiltinIqDraft).execution_options(include_deleted=True)).deleted_at is not None
    completion = h.client.get(f"/applications/{app.id}/assessments").json()["completion"]
    assert completion["received"]["iq"] and completion["processing"]["iq"] == "succeeded"
    context = next(row for row in h.client.get("/candidate/resume-contexts").json()["items"] if row["application_id"] == app.id)
    assert context["can_submit_assessments"]["iq"] is False
    upload = h.client.post(f"/applications/{app.id}/assessments/iq", headers=head, data={"provider": "mensa"},
        files=[("files", ("iq.png", picture(), "image/png"))])
    assert upload.status_code == 410 and upload.json()["detail"] == assessments.RETIRED


def test_late_submission_keeps_only_answers_saved_in_time(harness, monkeypatch, clock):
    h = harness; app, _, head = setup(h, monkeypatch)
    start(h, app.id, head); save(h, app.id, head, correct(1, 2))
    clock.advance(1500 + 30)  # past the limit but inside the network grace: payload accepted, marked timed out
    within = submit(h, app.id, head, correct(1, 2, 3)).json()["submission"]["result"]
    assert within["correct"] == 3 and within["timed_out"] and within["duration_seconds"] == 1500


def test_after_grace_saved_answers_are_submitted(harness, monkeypatch, clock):
    h = harness; app, _, head = setup(h, monkeypatch)
    start(h, app.id, head); save(h, app.id, head, correct(1, 2))
    clock.advance(1500 + service.GRACE_SECONDS + 1)
    late = submit(h, app.id, head, correct(*range(1, 36)))
    assert late.status_code == 201 and late.json()["submission"]["result"]["correct"] == 2


def test_abandoned_attempt_is_submitted_on_next_visit(harness, monkeypatch, clock):
    h = harness; app, _, head = setup(h, monkeypatch)
    start(h, app.id, head); save(h, app.id, head, correct(1, 2, 11))
    clock.advance(3600)
    view = h.client.get(path(app.id)).json()
    assert view["submission"]["result"]["score"] == 4 and view["submission"]["result"]["timed_out"]
    assert not view["can_submit"] and view["attempt"] is None
    assert h.db.scalar(select(BuiltinIqSubmission)).idempotency_key.startswith("expired-")


def test_save_after_grace_submits_and_reports_time_up(harness, monkeypatch, clock):
    h = harness; app, _, head = setup(h, monkeypatch)
    start(h, app.id, head); save(h, app.id, head, correct(1))
    clock.advance(1500 + service.GRACE_SECONDS + 1)
    response = save(h, app.id, head, correct(1, 2, 3))
    assert response.status_code == 409 and "Time is up" in response.json()["detail"]
    assert h.client.get(path(app.id)).json()["submission"]["result"]["correct"] == 1


@pytest.mark.parametrize("answers", [
    [{"question": 36, "choice": 0}], [{"question": 1, "choice": 6}], [{"question": 1, "choice": "0"}],
    [{"question": 1, "choice": True}], [{"question": 1, "choice": 0}, {"question": 1, "choice": 1}],
    [{"question": 1, "choice": 0, "correct": True}]])
def test_strict_validation(harness, monkeypatch, clock, answers):
    h = harness; app, _, head = setup(h, monkeypatch); start(h, app.id, head)
    assert save(h, app.id, head, answers).status_code == 422
    assert submit(h, app.id, head, answers).status_code == 422
    assert submit(h, app.id, head, [], questionnaire_id="invented").status_code == 409
    assert h.db.scalar(select(func.count()).select_from(BuiltinIqSubmission)) == 0


def test_client_cannot_send_score_or_clock(harness, monkeypatch, clock):
    h = harness; app, _, head = setup(h, monkeypatch)
    assert h.client.post(path(app.id) + "/attempt", headers=head, json={"questionnaire_id": QID, "started_at": "2020-01-01"}).status_code == 422
    start(h, app.id, head)
    response = h.client.post(path(app.id) + "/submissions", headers={**head, "Idempotency-Key": "score-forgery"},
        json={"questionnaire_id": QID, "answers": [], "result": {"iq": 145}})
    assert response.status_code == 422


def test_permissions_csrf_and_staff_view(harness, monkeypatch, clock):
    h = harness; app, _, head = setup(h, monkeypatch)
    assert h.client.post(path(app.id) + "/attempt", json={"questionnaire_id": QID}).status_code == 403
    start(h, app.id, head)
    assert submit(h, app.id, {**head, "Origin": "https://untrusted.example"}, correct(1)).status_code == 403
    assert submit(h, app.id, head, correct(1, 2)).status_code == 201
    h.login("carol"); assert h.client.get(path(app.id)).status_code == 404
    csrf = {"Origin": ORIGIN, "X-CSRF-Token": h.client.get("/auth/csrf").json()["csrf_token"]}
    assert submit(h, app.id, csrf, correct(1), key="other-candidate").status_code == 404
    h.login("manager"); headers(h)
    staff = h.client.get(f"/staff/applications/{app.id}/assessments").json()["builtin_iq"]
    assert staff["result"]["correct"] == 2 and len(staff["marks"]) == 35 and staff["marks"][0]["correct"]
    assert h.client.get(path(app.id)).status_code == 403
    h.db.add(Administrator(user_id=h.users["hr"].id)); h.db.commit()
    assert h.client.get(f"/admin/applications/{app.id}/assessments").json()["builtin_iq"]["result"]["iq"] == 57


def test_legacy_iq_upload_still_counts_and_closes_the_test(harness, monkeypatch, clock):
    h = harness; app, _, head = setup(h, monkeypatch)
    configuration = documents.context(h.db, app)[1]
    legacy = assessments.store.add_submission(h.db, application_id=app.id, configuration_id=configuration.id,
        kind="iq", provider="mensa", uploaded_by=h.users["bob"].id, idempotency_key="legacy-iq")
    assessments.store.add_image(h.db, legacy.id, 1, validate(picture(), "legacy.png")); h.db.commit()
    assert h.client.get(f"/applications/{app.id}/assessments").json()["completion"]["received"]["iq"]
    assert not h.client.get(path(app.id)).json()["can_submit"]
    assert start(h, app.id, head).status_code == 409


def test_concurrent_submissions_store_one_result(queue):
    q = queue; vid, uid = prepare(q)
    with q.sessions() as db:
        app_id = candidate_vacancies.apply(db, SimpleNamespace(user=db.get(User, uid)), vid).application_id
        service.start(db, app_id, uid, IqStartInput(questionnaire_id=QID))
    body = IqAnswersInput.model_validate({"questionnaire_id": QID, "answers": correct(1, 2)})
    def send(_):
        with q.sessions() as db:
            return service.submit(db, app_id, uid, body, "concurrent-iq")
    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = list(pool.map(send, range(4)))
    assert sum(not response["replayed"] for response in responses) == 1
    with q.sessions() as db:
        assert db.scalar(select(func.count()).select_from(BuiltinIqSubmission)) == 1
