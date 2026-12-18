"""External candidates use the shared tests without a candidate account."""
from types import SimpleNamespace

from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from app.models import Application, ProcessingJob
from app.db.soft_delete import soft_delete
from app.services import disc_fit, disc_reports, external_screening, iq_test, jobs
from test_auth import harness  # noqa: F401
from test_disc_questionnaire import payload as disc_payload
from test_external_screening import prepare
from test_vacancies import headers


def test_external_invite_is_stable_scoped_and_saves_both_reports(harness, monkeypatch):
    h = harness
    h.settings.llm_api_key = SecretStr("test-key")
    for service in (disc_fit, disc_reports):
        monkeypatch.setattr(service, "get_settings", lambda: h.settings)
    vacancy, _, head = prepare(h)
    staff = SimpleNamespace(user=h.users["hr"])

    def upload(name):
        return external_screening.upload(h.db, vacancy["id"], staff, f"upload-{name}", f"{name}.pdf",
            name.encode(), "pdf", {"text": None, "status": "extraction_failed", "truncated": False})["application_id"]

    application_id, other_id = upload("first"), upload("second")

    def issue(identifier):
        return h.client.post(f"/staff/applications/{identifier}/assessment-invite", headers=head)

    first = issue(application_id)
    assert first.status_code == 200, first.text
    assert issue(application_id).json() == first.json()
    other = issue(other_id)
    assert other.status_code == 200 and other.json() != first.json()
    assert issue(h.applications["bob"].id).status_code == 409
    public = "/assessment-invite"
    invite = {"X-Assessment-Invite": first.json()["path"].rsplit("/", 1)[-1]}
    other_invite = {"X-Assessment-Invite": other.json()["path"].rsplit("/", 1)[-1]}

    with TestClient(h.client.app) as guest:
        assert guest.post(f"/staff/applications/{application_id}/assessment-invite").status_code in {401, 403}
        assert guest.get(public, headers={"X-Assessment-Invite": "z" * 43}).status_code == 404
        assert guest.get(f"/applications/{application_id}/disc-questionnaire", headers=invite).status_code in {401, 403}
        status = guest.get(public, headers=invite)
        assert status.headers["Cache-Control"] == "no-store"
        assert status.json()["completed"] == {"disc": False, "iq": False}

        disc = public + "/disc-questionnaire"
        answers = disc_payload()
        draft = guest.put(disc + "/draft", headers=invite, json={**answers, "answers": answers["answers"][:1]})
        assert draft.status_code == 200, draft.text
        assert guest.get(disc, headers=invite).json()["draft"]["answers"] == answers["answers"][:1]
        disc_key = {**invite, "Idempotency-Key": "invite-disc-submission"}
        result = guest.post(disc + "/submissions", headers=disc_key, json=answers)
        assert result.status_code == 200, result.text
        assert result.json()["submission"]["application_id"] == application_id
        assert guest.post(disc + "/submissions", headers=disc_key, json=answers).json()["replayed"]
        analysis_jobs = list(h.db.scalars(select(ProcessingJob).where(ProcessingJob.application_id == application_id)))
        assert sorted(job.task_type for job in analysis_jobs) == ["disc.explain", "disc.fit"]
        assert all(job.requested_by_id == staff.user.id and jobs.scope_valid(h.db, job) for job in analysis_jobs)
        assert guest.get(public, headers=invite).json()["completed"] == {"disc": True, "iq": False}

        iq = public + "/iq-test"
        questionnaire = {"questionnaire_id": iq_test.definition()["questionnaire_id"]}
        attempt = guest.post(iq + "/attempt", headers=invite, json=questionnaire)
        assert attempt.status_code == 200, attempt.text
        iq_answers = {**questionnaire, "answers": [{"question": 1, "choice": iq_test.answer_key()[1]}]}
        assert guest.put(iq + "/attempt/answers", headers=invite, json=iq_answers).status_code == 200
        assert guest.get(iq, headers=invite).json()["attempt"]["answers"] == iq_answers["answers"]
        result = guest.post(iq + "/submissions", headers={**invite, "Idempotency-Key": "invite-iq-submission"}, json=iq_answers)
        assert result.status_code == 200, result.text
        assert result.json()["submission"]["application_id"] == application_id
        assert "marks" not in result.json()["submission"]
        assert guest.get(public, headers=invite).json()["completed"] == {"disc": True, "iq": True}
        assert guest.get(public, headers=other_invite).json()["completed"] == {"disc": False, "iq": False}

        reports = h.client.get(f"/staff/applications/{application_id}/assessments").json()
        assert reports["builtin_disc"]["scores"]
        assert reports["builtin_iq"]["marks"][0]["correct"]
        assert {job.id for job in h.db.scalars(select(ProcessingJob).where(
            ProcessingJob.application_id == application_id))} == {job.id for job in analysis_jobs}
        soft_delete(h.db, h.db.get(Application, application_id))
        h.db.commit()
        assert guest.get(public, headers=invite).status_code == 404

    manager = headers(h, "manager")
    assert h.client.post(f"/staff/applications/{other_id}/assessment-invite", headers=manager).status_code == 404
