"""Switching a vacancy between internal and external before anything has come in; no model calls."""
from sqlalchemy import select

from test_auth import harness  # noqa: F401
from test_vacancies import BASE, approve, created, scorecard, seed_scorecard
from app.crud import drafting as drafting_store, jobs as job_store, vacancies as vacancy_store
from app.models import Application, AuditEvent
from app.services import jobs


def switch(h, vacancy, head, is_external):
    return h.client.post(f"{BASE}/{vacancy['id']}/type", headers=head, json={"is_external": is_external})


def saved_interviews(h, vacancy_id, config_id, actor_id):
    """A saved interview question set on an approved version, as if drafted and reviewed."""
    config = vacancy_store.configuration(h.db, vacancy_id, config_id)
    criteria = [{"criterion_id": c.id, "name": c.name, "description": c.description, "weight": str(c.weight), "level": c.level,
        "anchors": [{"rating": a.rating, "description": a.description} for a in vacancy_store.anchors(h.db, c.id)]}
        for c in vacancy_store.criteria(h.db, config.id)]
    payload = {"kind": "interview", "configuration_id": config.id, "source_revision": config.revision,
        "brief": {"title": config.title, "seniority": config.seniority}, "short_brief": "", "facts": {}, "criteria": criteria,
        "question_count": 1, "model": "synthetic", "base_url": "https://example.com/v1", "timeout_seconds": 30, "max_tokens": 8000}
    proposal = {"questions": [{"question": "Walk me through a feature you built and tested.", "topic": "Delivery",
        "purpose": "Checks hands-on delivery.", "criterion_ids": [criteria[0]["criterion_id"]],
        "expected_indicators": ["Explains testing"], "follow_ups": []}], "assumptions": []}
    clock = job_store.clock(h.db)
    job, _ = job_store.insert_once(h.db, {"requested_by_id": actor_id, "vacancy_id": vacancy_id, "application_id": None,
        "task_type": "interview.generate", "payload": payload, "payload_hash": jobs.digest("x"), "idempotency_hash": jobs.digest(f"seed-{config_id}"),
        "status": "succeeded", "attempts": 1, "max_attempts": 3, "available_at": clock, "completed_at": clock})
    job_store.add_result(h.db, job.id, {"kind": "interview", "configuration_id": config.id, "source_revision": config.revision,
        "provider": "alibaba", "model": "synthetic", "proposal": proposal, "model_calls": 1})
    row = drafting_store.create_set(h.db, job_id=job.id, configuration_id=config.id, application_id=None, data=proposal)
    drafting_store.save_set(row, actor_id, clock)
    h.db.commit()
    return proposal


def test_external_to_internal_is_a_plain_switch(harness):
    h = harness
    vacancy, version, head = created(h, payload={"title": "Data Analyst", "is_external": True})
    assert vacancy["type_change"] == {"allowed": True, "reason": None, "new_version": False, "removes_rules": False}
    switched = switch(h, vacancy, head, False)
    assert switched.status_code == 200, switched.text
    assert switched.json()["is_external"] is False and len(switched.json()["versions"]) == 1
    assert switch(h, vacancy, head, False).status_code == 409


def test_internal_to_external_opens_a_rule_free_version_and_copies_interviews(harness):
    h = harness
    h.db.autoflush = False
    vacancy, version, head = created(h, with_scorecard=True)
    assert approve(h, vacancy, version, head).status_code == 200
    actor = h.users["hr"].id
    proposal = saved_interviews(h, vacancy["id"], version["id"], actor)
    view = h.client.get(f"{BASE}/{vacancy['id']}").json()
    assert view["type_change"] == {"allowed": True, "reason": None, "new_version": True, "removes_rules": True}

    switched = switch(h, vacancy, head, True).json()
    assert switched["is_external"] is True
    draft, original = switched["versions"]
    assert draft["status"] == "draft" and draft["version"] == 2 and draft["mandatory_rules"] == []
    assert original["status"] == "approved" and len(original["mandatory_rules"]) == 1
    # Same role form and criteria as the approved version.
    assert [c["name"] for c in draft["criteria"]] == [c["name"] for c in original["criteria"]]
    assert draft["jd"] == original["jd"] and draft["responsibilities"] == original["responsibilities"]

    approved = approve(h, vacancy, draft, head)
    assert approved.status_code == 200, approved.text
    new_id = draft["id"]
    copied = drafting_store.sets_for(h.db, new_id)
    assert len(copied) == 1 and copied[0].saved_by == actor and copied[0].configuration_id == new_id
    new_criteria = [c.id for c in vacancy_store.criteria(h.db, new_id)]
    assert copied[0].data["questions"][0]["criterion_ids"] == [new_criteria[0]]
    assert copied[0].data["questions"][0]["question"] == proposal["questions"][0]["question"]
    job = job_store.get(h.db, copied[0].job_id)
    assert job.status == "succeeded" and job.payload["configuration_id"] == new_id
    # The original version's questions are untouched.
    assert len(drafting_store.sets_for(h.db, version["id"])) == 1
    assert h.db.scalar(select(AuditEvent).where(AuditEvent.action == "interview.copied")) is not None
    assert h.db.scalar(select(AuditEvent).where(AuditEvent.action == "vacancy.type_changed")) is not None


def test_edited_role_form_drafts_new_interviews_instead_of_copying(harness):
    h = harness
    h.db.autoflush = False
    vacancy, version, head = created(h, with_scorecard=True)
    assert approve(h, vacancy, version, head).status_code == 200
    saved_interviews(h, vacancy["id"], version["id"], h.users["hr"].id)
    draft = switch(h, vacancy, head, True).json()["versions"][0]
    # Editing the role form clears the scorecard, so the edited version gets criteria again before approval.
    edited = seed_scorecard(h.db, vacancy["id"], draft["id"], h.users["hr"].id,
        {**scorecard(), "jd": "A different description.", "mandatory_rules": []})
    draft = edited["versions"][0]
    assert approve(h, vacancy, draft, head).status_code == 200
    assert drafting_store.sets_for(h.db, draft["id"]) == []


def test_switch_blocked_once_applications_arrive_or_work_is_running(harness):
    h = harness
    vacancy, version, head = created(h, payload={"title": "Data Analyst", "is_external": True})
    clock = job_store.clock(h.db)
    job, _ = job_store.insert_once(h.db, {"requested_by_id": h.users["hr"].id, "vacancy_id": vacancy["id"], "application_id": None,
        "task_type": "scorecard.generate", "payload": {"configuration_id": version["id"]}, "payload_hash": jobs.digest("y"),
        "idempotency_hash": jobs.digest("busy"), "status": "queued", "attempts": 0, "max_attempts": 3, "available_at": clock})
    h.db.commit()
    blocked = switch(h, vacancy, head, False)
    assert blocked.status_code == 409 and blocked.json()["detail"] == "Wait for drafting to finish"
    job.status = "failed"
    h.db.add(Application(vacancy_id=vacancy["id"], external_name="Applicant One"))
    h.db.commit()
    view = h.client.get(f"{BASE}/{vacancy['id']}").json()
    assert view["type_change"]["allowed"] is False and view["type_change"]["reason"] == "Resumes have already been uploaded"
    assert switch(h, vacancy, head, False).status_code == 409
