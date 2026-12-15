"""Built-in DISC and IQ results count for the candidate's other roles for six months."""
from datetime import timedelta
import pytest
from sqlalchemy import func, select
from test_auth import harness, ORIGIN  # noqa: F401
from test_documents import setup
from test_vacancies import created, approve
from test_disc_questionnaire import no_automatic_commentary, submit as submit_disc, save_draft  # noqa: F401
from test_iq_test import clock, correct, start, submit as submit_iq, path as iq_path  # noqa: F401
from app.db.soft_delete import soft_delete
from app.models import Application
from app.models.disc import BuiltinDiscSubmission
from app.models.iq import BuiltinIqSubmission
from app.services import application_policy


def other_role(h, vacancy_id=None, created_at=None):
    """Bob applies to a second approved role (or the given one) and is signed back in."""
    if vacancy_id is None:
        vacancy, version, head = created(h, with_scorecard=True)
        assert approve(h, vacancy, version, head).status_code == 200
        vacancy_id = vacancy["id"]
    application = Application(candidate_user_id=h.users["bob"].id, vacancy_id=vacancy_id)
    if created_at is not None:
        application.created_at = created_at
    h.db.add(application); h.db.commit()
    assert h.login("bob").status_code == 200
    return application, {"Origin": ORIGIN, "X-CSRF-Token": h.client.get("/auth/csrf").json()["csrf_token"]}


def disc_path(app_id):
    return f"/applications/{app_id}/disc-questionnaire"


def backdate(h, record, **delta):
    record.created_at = h.db.scalar(select(func.now())) - timedelta(**delta)
    h.db.commit()


def assessment_context(h, app_id):
    return next(row for row in h.client.get("/candidate/resume-contexts").json()["items"] if row["application_id"] == app_id)


def test_disc_result_is_reused_for_another_role(harness, monkeypatch):
    h = harness; first, _, head = setup(h, monkeypatch)
    assert submit_disc(h, first.id, head).status_code == 201
    second, head = other_role(h)
    view = h.client.get(disc_path(second.id)).json()
    assert not view["can_submit"] and view["draft"] is None
    reused = view["submission"]
    assert reused["reused"] is True and reused["application_id"] == second.id and len(reused["answers"]) == 28
    assert reused["scores"]["custom_method"] is True
    assert h.client.get(disc_path(first.id)).json()["submission"]["reused"] is False
    refused = submit_disc(h, second.id, head, key="second-role-disc")
    assert refused.status_code == 409 and "already counts for this application" in refused.json()["detail"]
    assert save_draft(h, second.id, head, [{"group": 1, "most_like": 0, "least_like": 1}]).status_code == 409
    results = h.client.get(f"/applications/{second.id}/assessments").json()
    assert results["builtin_disc"]["reused"] is True and results["completion"]["received"]["disc"]
    assert assessment_context(h, second.id)["can_submit_assessments"] == {"disc": False, "iq": True}
    assert h.db.scalar(select(func.count()).select_from(BuiltinDiscSubmission)) == 1


def test_iq_result_is_reused_for_another_role(harness, monkeypatch, clock):
    h = harness; first, _, head = setup(h, monkeypatch)
    assert start(h, first.id, head).status_code == 200
    assert submit_iq(h, first.id, head, correct(*range(1, 11))).status_code == 201
    second, head = other_role(h)
    view = h.client.get(iq_path(second.id)).json()
    assert not view["can_submit"] and view["attempt"] is None
    assert view["submission"]["reused"] is True and view["submission"]["result"]["correct"] == 10
    refused = start(h, second.id, head)
    assert refused.status_code == 409 and "already counts for this application" in refused.json()["detail"]
    assert submit_iq(h, second.id, head, correct(1), key="second-role-iq").status_code == 409
    completion = h.client.get(f"/applications/{second.id}/assessments").json()["completion"]
    assert completion["received"]["iq"] and completion["processing"]["iq"] == "succeeded"
    assert h.db.scalar(select(func.count()).select_from(BuiltinIqSubmission)) == 1


@pytest.mark.parametrize("age,reused", [({"days": 150}, True), ({"days": 200}, False)])
def test_results_older_than_six_months_before_applying_are_not_reused(harness, monkeypatch, age, reused):
    h = harness; first, _, head = setup(h, monkeypatch)
    assert submit_disc(h, first.id, head).status_code == 201
    backdate(h, h.db.scalar(select(BuiltinDiscSubmission)), **age)
    second, head = other_role(h)
    view = h.client.get(disc_path(second.id)).json()
    assert view["can_submit"] is not reused and (view["submission"] is not None) is reused
    if not reused:
        assert submit_disc(h, second.id, head, key="fresh-disc").status_code == 201


def test_own_result_wins_and_the_latest_other_result_is_reused(harness, monkeypatch):
    h = harness; first, _, head = setup(h, monkeypatch)
    assert submit_disc(h, first.id, head).status_code == 201
    old = h.db.scalar(select(BuiltinDiscSubmission)); backdate(h, old, days=400)
    second, head = other_role(h)
    assert submit_disc(h, second.id, head, key="second-own-disc").status_code == 201
    own = h.db.scalar(select(BuiltinDiscSubmission).where(BuiltinDiscSubmission.application_id == second.id))
    backdate(h, own, days=2); backdate(h, old, days=1)  # The first role's result is now the newest.
    view = h.client.get(disc_path(second.id)).json()["submission"]
    assert view["reused"] is False and view["id"] == own.id
    third, _ = other_role(h)
    reused = h.client.get(disc_path(third.id)).json()["submission"]
    assert reused["reused"] is True and reused["id"] == old.id


def test_archived_source_and_same_role_reapplication_are_not_reused(harness, monkeypatch):
    h = harness; first, _, head = setup(h, monkeypatch)
    assert submit_disc(h, first.id, head).status_code == 201
    again, _ = other_role(h, vacancy_id=first.vacancy_id)
    assert application_policy.reused(h.db, again, "disc") is None  # Reapplying is a fresh attempt.
    second, _ = other_role(h)
    assert application_policy.reused(h.db, second, "disc") is not None
    soft_delete(h.db, first); h.db.commit()
    assert application_policy.reused(h.db, second, "disc") is None
    assert h.client.get(disc_path(second.id)).json()["can_submit"] is True
