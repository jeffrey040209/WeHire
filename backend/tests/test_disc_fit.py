"""Staff-only DISC role fit: queued per application (fresh or reused DISC), worker-saved, never shown to candidates."""
import json
from types import SimpleNamespace
import pytest
from pydantic import SecretStr
from sqlalchemy import select
from test_disc_questionnaire import payload
from test_candidate_vacancies_postgresql import prepare
from test_jobs_postgresql import queue  # noqa: F401
from test_admin_concurrency import isolated_admin_engine  # noqa: F401
from test_vacancies import brief, publish_questions, seed_scorecard
from app.agents import disc_fit as agent
from app.agents.model_client import AlibabaProvider
from app.crud import jobs as job_store
from app.models import LLMCall, ProcessingJob, User, VacancyConfiguration
from app.models.disc import BuiltinDiscRoleFit
from app.schemas.disc import DiscSubmissionInput
from app.schemas.disc_fit import DiscRoleFit
from app.schemas.vacancy import RoleBriefInput
from app.services import assessments, candidate_vacancies, disc_fit, disc_questionnaire, disc_reports, jobs, vacancies
from app.workers.process_jobs import Worker


def fit():
    return {"profile": "The candidate's responses suggest a **direct, results-focused** style with a preference for **clear standards**.",
        "alignment": "strong", "summary": "The role centres on owning delivery and setting priorities, which suits a decisive style.",
        "strengths": ["Takes charge of priorities, matching the role's ownership of delivery.", "Keeps a steady pace on release planning and follow-up."],
        "strength_topics": ["Ownership", "Planning"],
        "considerations": ["May move faster than stakeholders expect; explore how they bring others along."], "consideration_topics": ["Stakeholders"],
        "interview_questions": ["Tell us about a time you had to slow down to bring a colleague along."],
        "strength_questions": ["Tell us about a delivery you owned from start to finish.", "Walk us through how you planned your last release."],
        "advisory_only": True}


def overview():
    return {"overview": "Your responses suggest you may prefer **decisive action** and **clear goals** in your work.", "self_reflection_only": True}


def approved_vacancy(db, user_id, title):
    vacancy = vacancies.create(db, RoleBriefInput(**{**brief(), "title": title}), user_id)
    vid, cid = vacancy["id"], vacancy["versions"][0]["id"]
    seed_scorecard(db, vid, cid, user_id)
    config = db.get(VacancyConfiguration, cid)
    vacancies.approve(db, vacancies.scoped(db, vid, user_id), config, config.revision, user_id)
    publish_questions(db, vid, cid, user_id)
    db.commit()
    return vid


def test_schema_rejects_hiring_shape_and_validator_removes_numbers_and_links():
    assert DiscRoleFit.model_validate(fit()).alignment == "strong"
    with pytest.raises(ValueError):
        DiscRoleFit.model_validate({**fit(), "alignment": "hire"})
    # A percentage or link is removed from the text rather than failing the fit; it never reaches staff.
    cleaned = agent.validate_fit(DiscRoleFit.model_validate({**fit(), "summary": "Dominance sits at 72% which suits the role, see https://example.com."}))
    assert "%" not in cleaned.summary and "http" not in cleaned.summary and "suits the role" in cleaned.summary
    assert "Never say the candidate is qualified" in agent.SYSTEM_PROMPT and "third person" in agent.SYSTEM_PROMPT
    assert "plain, everyday English" in agent.SYSTEM_PROMPT and "Do not name the DISC factors" in agent.SYSTEM_PROMPT
    assert "Put **bold** around the most important words" in agent.SYSTEM_PROMPT
    assert "exactly one open question per consideration" in agent.SYSTEM_PROMPT and "never a personality trait" in agent.SYSTEM_PROMPT


def test_every_point_has_its_topic_and_every_consideration_its_question():
    with pytest.raises(ValueError, match="one topic per strength"):
        DiscRoleFit.model_validate({**fit(), "strength_topics": ["Ownership"]})
    with pytest.raises(ValueError, match="one topic per consideration"):
        DiscRoleFit.model_validate({**fit(), "consideration_topics": ["Stakeholders", "Testing"]})
    with pytest.raises(ValueError, match="one question per consideration"):
        DiscRoleFit.model_validate({**fit(), "interview_questions": [fit()["interview_questions"][0], "Tell us about a time you planned a release."]})
    with pytest.raises(ValueError, match="at most one question per strength"):
        DiscRoleFit.model_validate({**fit(), "strength_questions": [*fit()["strength_questions"], "Tell us about a time you set a team's priorities."]})


def test_a_fit_asks_three_to_five_questions_with_strength_questions_filling_up():
    with pytest.raises(ValueError, match="3 to 5 questions"):
        DiscRoleFit.model_validate({**fit(), "strength_questions": fit()["strength_questions"][:1]})
    strengths = [f"Strength number {n} tied to a concrete task in the role." for n in range(4)]
    many = {**fit(), "strengths": strengths, "strength_topics": ["Ownership", "Planning", "Testing", "Data"],
            "considerations": [f"Consideration number {n} to explore with the candidate." for n in range(3)], "consideration_topics": ["Stakeholders", "Pace", "Detail"],
            "interview_questions": [f"Tell us about a time you handled case {n}." for n in range(3)]}
    assert len(DiscRoleFit.model_validate({**many, "strength_questions": [f"Tell us about strength {n} in practice." for n in range(2)]}).strength_questions) == 2
    with pytest.raises(ValueError, match="3 to 5 questions"):
        DiscRoleFit.model_validate({**many, "strength_questions": [f"Tell us about strength {n} in practice." for n in range(3)]})
    # No considerations: the strengths carry all the questions.
    alone = DiscRoleFit.model_validate({**many, "considerations": [], "consideration_topics": [], "interview_questions": [],
                                        "strength_questions": [f"Tell us about strength {n} in practice." for n in range(3)]})
    assert len(alone.strength_questions) == 3 and not alone.interview_questions
    assert "together make three to five questions" in agent.SYSTEM_PROMPT


def test_fit_is_queued_per_application_saved_by_worker_and_staff_only(queue, monkeypatch):
    q = queue; vid, uid = prepare(q)
    q.settings.llm_api_key = SecretStr("synthetic-only")
    for module in (disc_reports, disc_fit):
        monkeypatch.setattr(module, "get_settings", lambda: q.settings)
    prompts = []
    def generate(self, snap, messages, ctx):
        ctx.record_response({"model": snap.model, "usage": {"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30}})
        recruiter = messages[0]["content"].startswith("You help recruiters")
        if recruiter:
            prompts.append(messages[1]["content"])
        return json.dumps(fit() if recruiter else overview())
    monkeypatch.setattr(AlibabaProvider, "generate", generate)

    with q.sessions() as db:
        candidate = SimpleNamespace(user=db.get(User, uid))
        app_id = candidate_vacancies.apply(db, candidate, vid).application_id
        disc_questionnaire.submit(db, app_id, uid, DiscSubmissionInput.model_validate(payload()), "fit-disc-first")
        job = db.scalar(select(ProcessingJob).where(ProcessingJob.task_type == "disc.fit", ProcessingJob.application_id == app_id))
        assert job is not None and job.requested_by_id == uid and job.payload["role"]["title"]
        first_job = job.id
    worker = Worker(sessions=q.sessions); worker.register()
    assert worker.tick() and worker.tick()

    with q.sessions() as db:
        assert job_store.get(db, first_job).status == "succeeded"
        row = db.scalar(select(BuiltinDiscRoleFit).where(BuiltinDiscRoleFit.application_id == app_id))
        assert row.fit["alignment"] == "strong" and row.job_id == first_job
        call = db.scalar(select(LLMCall).where(LLMCall.job_id == first_job))
        assert call.agent_name == "disc_fit" and call.validation_status == "passed"
        assert len(prompts) == 1 and brief()["title"] in prompts[0]
        # Candidates never receive the fit; assigned staff do.
        assert "role_fit" not in assessments.listing(db, app_id, uid)["builtin_disc"]
        staff_view = assessments.listing(db, app_id, q.user_id, staff=True)["builtin_disc"]["role_fit"]
        assert staff_view["fit"]["alignment"] == "strong" and staff_view["role_title"] == brief()["title"]
        assert staff_view["job"]["status"] == "succeeded"
        # A saved fit is not queued again.
        before = db.query(ProcessingJob).count()
        assessments.request_role_fit(db, app_id, SimpleNamespace(user=db.get(User, q.user_id)), "staff-fit-again")
        assert db.query(ProcessingJob).count() == before

        # Applying to another role reuses the DISC result and queues a fit for that role.
        other = approved_vacancy(db, q.user_id, "Customer Success Lead")
        other_app = candidate_vacancies.apply(db, candidate, other).application_id
        reused = db.scalar(select(ProcessingJob).where(ProcessingJob.task_type == "disc.fit", ProcessingJob.application_id == other_app))
        assert reused is not None and reused.requested_by_id == uid
        assert reused.payload["configuration_id"] != job_store.get(db, first_job).payload["configuration_id"]
        assert reused.payload["submission_id"] == job_store.get(db, first_job).payload["submission_id"]


def test_staff_request_explains_missing_disc_and_unconfigured_model(queue, monkeypatch):
    q = queue; vid, uid = prepare(q)
    staff = None
    with q.sessions() as db:
        staff = SimpleNamespace(user=db.get(User, q.user_id))
        app_id = candidate_vacancies.apply(db, SimpleNamespace(user=db.get(User, uid)), vid).application_id
        with pytest.raises(jobs.JobError) as error:
            assessments.request_role_fit(db, app_id, staff, "staff-fit-early")
        assert error.value.status == 409 and "DISC" in error.value.detail
        db.rollback()
        unconfigured = q.settings.model_copy(update={"llm_api_key": None})
        monkeypatch.setattr(disc_reports, "get_settings", lambda: unconfigured)
        monkeypatch.setattr(disc_fit, "get_settings", lambda: unconfigured)
        disc_questionnaire.submit(db, app_id, uid, DiscSubmissionInput.model_validate(payload()), "fit-disc-unconfigured")
        # Automatic queueing skipped quietly; the staff button explains why.
        assert db.scalar(select(ProcessingJob).where(ProcessingJob.task_type == "disc.fit")) is None
        with pytest.raises(jobs.JobError) as error:
            assessments.request_role_fit(db, app_id, staff, "staff-fit-unconfigured")
        assert error.value.status == 503
        db.rollback()
        configured = q.settings.model_copy(update={"llm_api_key": SecretStr("synthetic-only")})
        monkeypatch.setattr(disc_fit, "get_settings", lambda: configured)
        view = assessments.request_role_fit(db, app_id, staff, "staff-fit-configured")
        assert view["job"]["status"] == "queued" and view["fit"] is None
        job = job_store.get(db, view["job"]["id"])
        assert job.requested_by_id == q.user_id and jobs.scope_valid(db, job)
