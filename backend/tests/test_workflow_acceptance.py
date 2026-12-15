"""Connected acceptance checks against isolated PostgreSQL; all model responses are synthetic."""

from io import BytesIO
from types import SimpleNamespace

from pypdf import PdfWriter
from fastapi.testclient import TestClient
from sqlalchemy import select, func

from app.main import app
from app.db.session import get_db_session
from app.core import security
from app.api.routes import auth as auth_routes, documents as document_routes
from app.crud import jobs as job_store
from app.models import (
    User,
    UserRole,
    Role,
    RecruitmentRun,
    ProcessingJob,
    GraphCheckpoint,
    ScreeningResult,
    LLMCall,
    ScreeningDecision,
    CandidateEvidence,
    AssessmentInterpretation,
)
from app.schemas.questionnaire import GenerationRequest, PublishRequest
from app.schemas.matching import MatchingSnapshot
from app.services import (
    recruitment_pipeline as pipeline,
    questionnaires,
    scorecards,
    documents,
    evidence,
    candidate_discovery,
    matching,
    review,
    quality,
    assessments,
)
from app.workers.process_jobs import Worker
from test_jobs_postgresql import queue  # noqa: F401
from test_admin_concurrency import isolated_admin_engine  # noqa: F401
from test_drafting_postgresql import setup, auth
from test_evidence_postgresql import mock
from test_evidence import output as extracted_evidence
from test_matching_postgresql import response as ratings
from test_documents import text_pdf
from test_assessments import picture, extracted, explanation, legacy
from test_auth import ORIGIN


def test_candidate_api_to_checkpointed_screening_and_independent_assessments(
    queue, monkeypatch
):
    q = queue
    q.settings.auth_cookie_secure = False
    q.settings.cors_origins = [ORIGIN]
    vid, cid, _ = setup(q, monkeypatch, approved=True)
    for module in (
        pipeline,
        questionnaires,
        scorecards,
        documents,
        evidence,
        candidate_discovery,
        matching,
        review,
        quality,
        assessments,
        security,
        auth_routes,
        document_routes,
    ):
        monkeypatch.setattr(module, "get_settings", lambda: q.settings)
    monkeypatch.setattr(
        pipeline, "enabled", lambda: q.settings.recruitment_automation_enabled
    )
    q.settings.recruitment_automation_enabled = False
    password = "synthetic-acceptance-password"
    with q.sessions() as db:
        candidate = User(
            email="acceptance@example.com",
            password_hash=security.password_hasher.hash(password),
        )
        db.add(candidate)
        db.flush()
        db.add(
            UserRole(
                user_id=candidate.id,
                role_id=db.scalar(select(Role.id).where(Role.name == "candidate")),
            )
        )
        generated = questionnaires.enqueue(
            db, auth(q, db), vid, cid, GenerationRequest(), "acceptance-questionnaire"
        )

    def tick():
        # Rebuild the Worker every time: continuation comes from DB state/checkpoints, not Python memory.
        worker = Worker(sessions=q.sessions)
        worker.register()
        assert worker.tick()

    with q.sessions() as db:
        rule = job_store.get(db, generated["id"]).payload["rules"][0]
    mock(
        monkeypatch,
        [
            {
                "questions": [
                    {
                        "rule_id": rule["rule_id"],
                        "question": "Do you hold the stated certification?",
                        "combination": "all",
                    }
                ],
                "review_flags": [],
            }
        ],
    )
    tick()
    with q.sessions() as db:
        questionnaire = questionnaires.store.by_job(db, generated["id"])
        questionnaires.publish(
            db,
            SimpleNamespace(
                user=job_store.user(db, q.user_id), roles=frozenset({"hr"})
            ),
            vid,
            cid,
            questionnaire.id,
            PublishRequest(review_confirmed=True),
        )
    q.settings.recruitment_automation_enabled = True

    # FastAPI requires a generator dependency, not the contextmanager wrapper itself.
    def session_dependency():
        with q.sessions() as db:
            yield db

    app.dependency_overrides[get_db_session] = session_dependency
    try:
        with TestClient(app) as client:

            def login(email, secret):
                client.cookies.clear()
                result = client.post(
                    "/auth/login",
                    json={"email": email, "password": secret},
                    headers={"Origin": ORIGIN},
                )
                assert result.status_code == 200, result.text
                return {
                    "Origin": ORIGIN,
                    "X-CSRF-Token": client.get("/auth/csrf").json()["csrf_token"],
                }

            head = login("acceptance@example.com", password)
            assert client.get(f"/candidate/vacancies/{vid}").status_code == 200
            applied = client.post(f"/candidate/vacancies/{vid}/apply", headers=head)
            assert applied.status_code == 201, applied.text
            aid = applied.json()["application_id"]
            assert (
                client.post(f"/candidate/vacancies/{vid}/apply", headers=head).json()[
                    "application_id"
                ]
                == aid
            )
            questions = client.get(f"/applications/{aid}/mandatory-questions").json()
            answer = {
                "configuration_id": cid,
                "questionnaire_id": questions["questionnaire_id"],
                "previous_submission_id": questions["previous_submission_id"],
                "answers": [
                    {"question_id": item["question_id"], "answer": "yes"}
                    for item in questions["questions"]
                ],
            }
            saved = client.post(
                f"/applications/{aid}/mandatory-answers",
                headers={**head, "Idempotency-Key": "acceptance-answers"},
                json=answer,
            )
            assert saved.status_code == 200, saved.text
            path = f"/applications/{aid}/resumes"

            def upload(data, key):
                return client.post(
                    path,
                    headers={**head, "Idempotency-Key": key},
                    files={"file": ("synthetic.pdf", data, "application/pdf")},
                )

            original = text_pdf()
            submitted = upload(original, "acceptance-resume")
            assert submitted.status_code == 201, submitted.text
            did = submitted.json()["document"]["id"]
            assert upload(original, "acceptance-resume").json()["replayed"]
            with q.sessions() as db:
                run = db.scalar(
                    select(RecruitmentRun).where(RecruitmentRun.document_id == did)
                )
                rid = run.id
                assert job_store.get(db, run.stage_job_id).task_type == "resume.extract"
                assert (
                    db.scalar(
                        select(func.count())
                        .select_from(RecruitmentRun)
                        .where(RecruitmentRun.document_id == did)
                    )
                    == 1
                )
            mock(monkeypatch, [extracted_evidence()])
            tick()
            # Candidate indexing is independent of graph progression and calls no chat model.
            # This fixture deliberately has no embedding configuration; explicitly drain its job
            # before installing the next stage's synthetic model response.
            tick()
            with q.sessions() as db:
                index_job = db.scalar(select(ProcessingJob).where(ProcessingJob.task_type == "candidate.index"))
                assert index_job.status == "succeeded"
                assert job_store.result(db, index_job.id).data["status"] == "awaiting_configuration"
            with q.sessions() as db:
                job = job_store.get(db, db.get(RecruitmentRun, rid).stage_job_id)
                assert job.task_type == "resume.match"
                snap = MatchingSnapshot.model_validate(job.payload)
                assert snap.configuration_id == cid and snap.document_id == did
            mock(monkeypatch, [ratings(snap)])
            tick()
            recommendation = {
                "category": "standard_review",
                "rationale": "Supported rubric findings require staff review.",
                "strengths": [],
                "gaps": [],
                "human_review_required": True,
            }
            mock(monkeypatch, [recommendation])
            tick()
            mock(monkeypatch, [{"issues": []}])
            tick()
            assert client.get(f"/staff/applications/{aid}/review").status_code == 403
            assert client.get(path + f"/{did}/download").content == original
            assert client.get(f"/applications/{aid}/assessments").json()["completion"][
                "missing"
            ] == ["disc", "iq"]
            head = login("queue@example.com", "test-only-password")
            inspected = client.get(f"/staff/applications/{aid}/review")
            assert inspected.status_code == 200, inspected.text
            current = inspected.json()
            assert current["quality"]["verdict"] == "passed"
            assert current["eligibility"]["current"]["state"] == "met"
            assert current["calculation"]["final_total"] == "75.00"
            decision = {
                "review_context": current["review_context"],
                "recommendation_id": current["recommendation"]["id"],
                "outcome": "shortlist",
                "confirmed": True,
            }
            assert (
                client.post(
                    f"/staff/applications/{aid}/decisions", json=decision
                ).status_code
                == 403
            )
            decided = client.post(
                f"/staff/applications/{aid}/decisions",
                headers={**head, "Idempotency-Key": "acceptance-decision"},
                json=decision,
            )
            assert decided.status_code == 200, decided.text
            with q.sessions() as db:
                before = db.scalar(
                    select(ScreeningResult).where(ScreeningResult.application_id == aid)
                ).calculation
                result_count = db.scalar(
                    select(func.count()).select_from(ScreeningResult)
                )
                run = db.get(RecruitmentRun, rid)
                assert run.status == "ready" and run.configuration_id == cid
                assert (
                    db.scalar(
                        select(func.count())
                        .select_from(GraphCheckpoint)
                        .where(GraphCheckpoint.run_id == rid)
                    )
                    > 3
                )
                count = db.scalar(select(func.count()).select_from(ProcessingJob))
                pipeline.advance(db, run)
                db.commit()
                assert (
                    db.scalar(select(func.count()).select_from(ProcessingJob)) == count
                )
                assert (
                    db.scalar(select(func.count()).select_from(ScreeningDecision)) == 1
                )
                assert (
                    db.scalar(select(func.count()).select_from(CandidateEvidence)) > 0
                )
                calls = list(
                    db.scalars(
                        select(LLMCall).where(
                            LLMCall.job_id.in_(
                                select(ProcessingJob.id).where(
                                    ProcessingJob.application_id == aid
                                )
                            )
                        )
                    )
                )
                assert len(calls) == 4 and all(
                    call.call_purpose != "repair" for call in calls
                )
            head = login("acceptance@example.com", password)
            retired = client.post(
                f"/applications/{aid}/assessments/iq",
                headers={**head, "Idempotency-Key": "acceptance-retired"},
                data={"provider": "mensa"},
                files=[("files", ("synthetic.png", picture(), "image/png"))],
            )
            assert retired.status_code == 410, retired.text
            for kind, provider in [("disc", "123test"), ("iq", "mensa")]:
                # Screenshot uploads are retired; legacy submissions are still interpreted.
                with q.sessions() as db:
                    candidate_id = db.scalar(
                        select(User.id).where(User.email == "acceptance@example.com")
                    )
                    legacy(db, aid, candidate_id, kind, provider, key="acceptance-" + kind)
                report, summary = extracted(), explanation()
                if kind == "iq":
                    report = {
                        "status": "readable",
                        "transcriptions": [{"image": 1, "text": "Reported IQ: 97."}],
                        "fields": [
                            {
                                "label": "Reported IQ",
                                "value": "97",
                                "image": 1,
                                "quote": "Reported IQ: 97.",
                            }
                        ],
                    }
                    summary = {
                        "summary_sentences": [
                            "The screenshot reports an IQ result of 97.",
                            "This candidate-supplied result is unverified.",
                        ],
                        "highlights": ["97", "unverified"],
                        "limitations": [
                            "The screenshot is not independently verified."
                        ],
                    }
                mock(monkeypatch, [report, summary])
                tick()
            complete = client.get(f"/applications/{aid}/assessments").json()[
                "completion"
            ]
            # Both legacy screenshots are interpreted (two interpretations below); a legacy IQ
            # screenshot still fills the IQ slot, but only the built-in DISC test fills the DISC slot.
            assert not complete["complete"] and complete["missing"] == ["disc"]
            assert complete["processing"] == {"disc": "not_submitted", "iq": "succeeded"}
            with q.sessions() as db:
                assert (
                    db.scalar(
                        select(func.count()).select_from(AssessmentInterpretation)
                    )
                    == 2
                )
                assert (
                    db.scalar(select(func.count()).select_from(ScreeningResult))
                    == result_count
                )
                assert (
                    db.scalar(
                        select(ScreeningResult).where(
                            ScreeningResult.application_id == aid
                        )
                    ).calculation
                    == before
                )
            writer = PdfWriter(clone_from=BytesIO(original))
            writer.add_metadata({"/Title": "Replacement fixture"})
            exported = BytesIO()
            writer.write(exported)
            replacement = upload(exported.getvalue(), "acceptance-replacement")
            # A submitted resume is final: the replacement is refused and screening keeps the original.
            assert replacement.status_code == 409, replacement.text
            assert client.get(path + f"/{did}/download").content == original
            with q.sessions() as db:
                assert db.get(RecruitmentRun, rid).document_id == did
                assert (
                    db.scalar(
                        select(func.count())
                        .select_from(RecruitmentRun)
                        .where(
                            RecruitmentRun.application_id == aid,
                            RecruitmentRun.kind == "screening",
                        )
                    )
                    == 1
                )
    finally:
        app.dependency_overrides.clear()
