"""Switching back to a level screened before restores its score, recommendation and quality check without model
calls, but only while every input they read is unchanged. Mocked stores only, no database, no paid calls."""
from types import SimpleNamespace

import pytest

from app.schemas.review import Recommendation
from app.schemas.vacancy import RoleBriefInput
from app.services import quality, review
from test_quality import snapshot as quality_snapshot
from test_review import proposal, snapshot as recommendation_snapshot

AUTH = SimpleNamespace(user=SimpleNamespace(id=5))
SOURCE = SimpleNamespace(id=722, task_type="resume.match", vacancy_id=3, application_id=1)  # the earlier Senior screening
SCREENED = SimpleNamespace(id=71)                                                      # its score, saved again now


def _recommendation(monkeypatch, *, category="standard_review", changed=None, technical=False, events=None, jobs=None):
    """An earlier recommendation 60 for screening result 62, a newer one 61 written at another level, and a snapshot
    built now for result 71."""
    earlier = SimpleNamespace(id=60, job_id=724, screening_result_id=62, category=category, data=proposal())
    other = SimpleNamespace(id=61, job_id=725, screening_result_id=70, category="standard_review")
    before = recommendation_snapshot().model_copy(update={"screening_result_id": 62, "level_source": "experience"})
    elsewhere = before.model_copy(update={"screening_result_id": 70, "level": "junior"})
    now = recommendation_snapshot(technical=technical).model_copy(update={"screening_result_id": 71, "level_source": "staff", **(changed or {})})
    payloads = {724: before, 725: elsewhere}
    monkeypatch.setattr(review.store, "recommendations", lambda db, app_id: [other, earlier])
    monkeypatch.setattr(review.job_store, "get", lambda db, job_id: SimpleNamespace(id=job_id, status="succeeded", payload=payloads[job_id].model_dump(mode="json")))
    monkeypatch.setattr(review.job_store, "result", lambda db, job_id: SimpleNamespace(data={"output": proposal(), "model_calls": 1}))
    monkeypatch.setattr(review, "snapshot", lambda db, auth, app_id, result_id, feedback=(): (None, None, now))
    def completed_job(db, auth, source, task_type, payload, fingerprint, key):
        (jobs if jobs is not None else []).append((task_type, payload["screening_result_id"], payload["model"], key))
        return SimpleNamespace(id=770, vacancy_id=3)
    monkeypatch.setattr(review.matching, "completed_job", completed_job)
    monkeypatch.setattr(review.job_store, "add_result", lambda db, job_id, data: None)
    monkeypatch.setattr(review.store, "add_recommendation", lambda db, **values: SimpleNamespace(id=80, **values))
    monkeypatch.setattr(review.audit, "record", lambda db, action, **kwargs: (events if events is not None else []).append(action))
    return earlier, before


def test_an_unchanged_recommendation_is_saved_again_for_the_restored_score(monkeypatch):
    events, jobs = [], []
    earlier, before = _recommendation(monkeypatch, events=events, jobs=jobs)
    job, row, previous = review.reuse_recommendation(None, AUTH, 1, SOURCE, SCREENED, "key")
    assert previous is earlier and row.screening_result_id == 71 and row.category == "standard_review"  # not 61, written at another level
    assert row.data == Recommendation.model_validate(proposal()).model_dump(mode="json")  # the earlier output, unchanged
    assert jobs == [("resume.recommend", 71, before.model, "key:recommendation")] and events == ["review.recommendation_reused"]


def test_a_recommendation_written_by_another_model_is_still_restored_and_keeps_its_model(monkeypatch):
    jobs = []
    earlier, before = _recommendation(monkeypatch, jobs=jobs, changed={"model": "another-model", "temperature": 0.2})
    assert review.reuse_recommendation(None, AUTH, 1, SOURCE, SCREENED, "key")[2] is earlier
    assert jobs == [("resume.recommend", 71, before.model, "key:recommendation")]  # the model that wrote it, not the current one


def test_a_failed_attempt_at_this_level_does_not_hide_an_older_recommendation(monkeypatch):
    """A comparison reused from a screening whose recommendation failed still finds the older one with equal inputs."""
    jobs = []
    earlier, _ = _recommendation(monkeypatch, jobs=jobs)
    comparison = SimpleNamespace(id=763, task_type="resume.compare", vacancy_id=3, application_id=1)
    assert review.reuse_recommendation(None, AUTH, 1, comparison, SCREENED, "key")[2] is earlier and len(jobs) == 1


@pytest.mark.parametrize("case", [
    {"changed": {"eligibility": {"current": {"state": "not_met"}}}},          # mandatory answers changed
    {"changed": {"role_context": RoleBriefInput(title="Senior engineer", seniority="senior")}},  # role brief changed
    {"technical": True},                                                        # the restored score has a technical issue
    {"category": "processing_issue"},                                           # nothing worth restoring
])
def test_a_recommendation_is_written_again_when_anything_it_read_changed(monkeypatch, case):
    jobs = []
    _recommendation(monkeypatch, jobs=jobs, **case)
    assert review.reuse_recommendation(None, AUTH, 1, SOURCE, SCREENED, "key") is None and jobs == []


def test_nothing_is_restored_without_a_saved_score():
    assert review.reuse_recommendation(None, AUTH, 1, SOURCE, None, "key") is None


def _validation(monkeypatch, *, rerun=None, changed=None, events=None, jobs=None):
    checked = SimpleNamespace(id=50, job_id=726, round=0, verdict="passed", rerun_target=rerun, data={"issues": [], "model_calls": 1})
    before = quality_snapshot(recommendation_id=60, screening_result_id=62, level_source="experience", today="2026-12-21")
    now = quality_snapshot(recommendation_id=80, screening_result_id=71, level_source="staff", today="2026-12-22", **(changed or {}))
    monkeypatch.setattr(quality, "latest", lambda db, recommendation_id: checked if recommendation_id == 60 else None)
    monkeypatch.setattr(quality.job_store, "get", lambda db, job_id: SimpleNamespace(id=job_id, status="succeeded", payload=before.model_dump(mode="json")))
    monkeypatch.setattr(quality.job_store, "result", lambda db, job_id: SimpleNamespace(data={"output": {"issues": []}, "model_calls": 1}))
    monkeypatch.setattr(quality, "snapshot", lambda db, auth, app_id, recommendation_id, round=0, allow_rerun=False: (None, now))
    def completed_job(db, auth, source, task_type, payload, fingerprint, key):
        (jobs if jobs is not None else []).append((task_type, payload["recommendation_id"], key))
        return SimpleNamespace(id=771, vacancy_id=3)
    monkeypatch.setattr(quality.review.matching, "completed_job", completed_job)
    monkeypatch.setattr(quality.job_store, "add_result", lambda db, job_id, data: None)
    saved = []
    monkeypatch.setattr(quality.store, "add", lambda db, **values: saved.append(values))
    monkeypatch.setattr(quality.audit, "record", lambda db, action, **kwargs: (events if events is not None else []).append(action))
    return saved


def test_an_unchanged_quality_check_is_saved_again_for_the_restored_recommendation(monkeypatch):
    events, jobs = [], []
    saved = _validation(monkeypatch, events=events, jobs=jobs)
    job = quality.reuse_validation(None, AUTH, 1, SimpleNamespace(id=60), SimpleNamespace(id=80, job_id=770), "key")
    assert job.id == 771 and jobs == [("resume.validate", 80, "key:validation")] and events == ["review.validation_reused"]
    assert saved == [{"job_id": 771, "application_id": 1, "recommendation_id": 80, "round": 0, "verdict": "passed",
        "rerun_target": None, "data": {"issues": [], "model_calls": 1}}]


def test_a_quality_check_by_another_model_is_still_restored(monkeypatch):
    jobs = []
    _validation(monkeypatch, jobs=jobs, changed={"model": "another-model"})
    assert quality.reuse_validation(None, AUTH, 1, SimpleNamespace(id=60), SimpleNamespace(id=80, job_id=770), "key").id == 771 and len(jobs) == 1


@pytest.mark.parametrize("case", [{"rerun": "recommendation"}, {"changed": {"checks": [{"kind": "version_mismatch", "severity": "warning",
    "summary": "Newer approved requirements exist; this application stays pinned to its original configuration."}]}}])
def test_a_quality_check_runs_again_when_it_asked_for_a_rerun_or_its_checks_changed(monkeypatch, case):
    jobs = []
    _validation(monkeypatch, jobs=jobs, **case)
    assert quality.reuse_validation(None, AUTH, 1, SimpleNamespace(id=60), SimpleNamespace(id=80, job_id=770), "key") is None and jobs == []


def _change_level(monkeypatch, calls, *, comparison, reused=None, checked=None, created=True):
    app = SimpleNamespace(vacancy_id=3, experience_years=4.0)
    monkeypatch.setattr(review.documents, "owned", lambda *args, **kwargs: app)
    monkeypatch.setattr(review.vacancies, "scoped", lambda *args, **kwargs: SimpleNamespace(status="active"))
    monkeypatch.setattr(review.vacancies, "level_names", lambda levels: ["junior", "senior"])
    monkeypatch.setattr(review.document_store, "application", lambda *args, **kwargs: None)
    monkeypatch.setattr(review.document_store, "versions", lambda db, app_id: [SimpleNamespace(id=2, configuration_id=1)])
    monkeypatch.setattr(review.vacancy_store, "configuration", lambda *args: SimpleNamespace(id=1, levels=[]))
    monkeypatch.setattr(review, "is_screening_in_progress", lambda *args: False)
    monkeypatch.setattr(review.matching.evidence_store, "runs", lambda db, document_id: [SimpleNamespace(id=4)])
    monkeypatch.setattr(review.matching.store, "place", lambda *args: calls.append("place"))
    monkeypatch.setattr(review.audit, "record", lambda *args, **kwargs: None)
    monkeypatch.setattr(review.matching, "reusable_comparison", lambda *args: comparison)
    monkeypatch.setattr(review.matching, "enqueue", lambda *args: calls.append("score"))
    monkeypatch.setattr(review.matching, "reuse_comparison", lambda db, auth, source, key: (SimpleNamespace(id=765), SCREENED, created))
    monkeypatch.setattr(review, "reuse_recommendation", lambda *args: reused)
    monkeypatch.setattr(review.quality, "reuse_validation", lambda *args: checked)
    monkeypatch.setattr(review.recruitment_pipeline, "on_manual", lambda db, job: calls.append(("run", job.id)))
    monkeypatch.setattr(review.recruitment_pipeline, "on_job", lambda db, job: calls.append(("advance", job.id)))
    monkeypatch.setattr(review, "view", lambda *args: "view")
    db = SimpleNamespace(commit=lambda: calls.append("commit"), flush=lambda: calls.append("flush"))
    assert review.change_level(db, AUTH, 1, SimpleNamespace(level="senior"), "key") == "view"


@pytest.mark.parametrize("comparison,reused,checked,created,expected", [
    (None, None, None, True, ["place", "score"]),                                          # nothing to reuse: score again
    (SOURCE, None, None, True, ["place", ("run", 765), "flush", ("advance", 765), "commit"]),  # score only: recommend next
    (SOURCE, (SimpleNamespace(id=770), "row", "earlier"), None, True,
        ["place", ("run", 770), "flush", ("advance", 770), "commit"]),                    # recommendation too: check next
    (SOURCE, (SimpleNamespace(id=770), "row", "earlier"), SimpleNamespace(id=771), True,
        ["place", ("run", 771), "flush", ("advance", 771), "commit"]),                    # everything: the run finishes
    (SOURCE, None, None, False, ["place", "commit"]),                                      # a replay starts nothing
])
def test_a_level_change_continues_from_the_last_reused_step(monkeypatch, comparison, reused, checked, created, expected):
    calls = []
    _change_level(monkeypatch, calls, comparison=comparison, reused=reused, checked=checked, created=created)
    assert calls == expected


def test_reuse_events_are_allowed():
    from app.services.audit import ACTIONS
    assert {"review.recommendation_reused", "review.validation_reused"} <= ACTIONS
