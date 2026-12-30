from app.api.routes.external_screening import router as external_screening_router
from app.api.routes.interview_competencies import router as interview_competencies_router
from app.api.routes.interview_feedback import router as interview_feedback_router
from app.api.routes.vacancy_knowledge import router as vacancy_knowledge_router
from app.api.routes.interview_questions import router as interview_question_router
from app.api.routes.discovery import router as discovery_router, vacancies_router as discovery_vacancies_router
from app.api.routes.pipeline_board import router as pipeline_board_router
from app.api.routes.candidate_discovery import router as candidate_discovery_router
from contextlib import asynccontextmanager
from collections.abc import AsyncGenerator

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes.assistant import router as assistant_router
from app.api.routes.drafting import router as drafting_router
from app.api.routes.library import router as library_router
from app.api.routes.review import router as review_router
from app.api.routes.interviews import router as interviews_router
from app.api.routes.offers import router as offers_router
from app.api.routes.candidate_profiles import router as candidate_profiles_router
from app.api.routes.pipeline import router as pipeline_router
from app.api.routes.matching import router as matching_router
from app.api.routes.eligibility import router as eligibility_router
from app.api.routes.questionnaires import router as questionnaires_router
from app.api.routes.candidate_vacancies import router as candidate_vacancies_router
from app.api.routes.evidence import router as evidence_router
from app.api.routes.ai_models import router as ai_models_router
from app.api.routes.documents import router as documents_router
from app.api.routes.scorecards import router as scorecards_router
from app.api.routes.jobs import router as jobs_router
from app.api.routes.health import router as health_router
from app.api.routes.auth import router as auth_router
from app.api.routes.account import router as account_router
from app.api.routes.access import router as access_router
from app.api.routes.admin import router as admin_router
from app.api.routes.vacancies import router as vacancies_router
from app.api.routes.setup import router as setup_router
from app.api.routes.salary import router as salary_router
from app.api.routes.assessments import router as assessment_router
from app.api.routes.assessment_invites import router as assessment_invite_router
from app.api.routes.notifications import router as notification_router
from app.api.routes.photos import router as photo_router
from app.api.routes.disc import router as disc_router
from app.api.routes.iq import router as iq_router
from app.core.config import get_settings
from app.db.session import dispose_engine

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    try:
        yield
    finally:
        dispose_engine()


app = FastAPI(title=settings.app_name, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router)
app.include_router(auth_router)
app.include_router(account_router)
app.include_router(access_router)
app.include_router(setup_router)
app.include_router(admin_router)
app.include_router(vacancies_router)
app.include_router(drafting_router)
app.include_router(salary_router)
app.include_router(jobs_router)
app.include_router(scorecards_router)
app.include_router(documents_router)
app.include_router(assessment_router)
app.include_router(assessment_invite_router)
app.include_router(disc_router)
app.include_router(iq_router)
app.include_router(candidate_vacancies_router)
app.include_router(evidence_router)
app.include_router(questionnaires_router)
app.include_router(eligibility_router)
app.include_router(matching_router)
app.include_router(pipeline_router)
app.include_router(review_router)
app.include_router(interviews_router)
app.include_router(offers_router)
app.include_router(candidate_profiles_router)
app.include_router(library_router)
app.include_router(assistant_router)
app.include_router(candidate_discovery_router)
app.include_router(discovery_router)
app.include_router(discovery_vacancies_router)
app.include_router(pipeline_board_router)
app.include_router(external_screening_router)
app.include_router(interview_competencies_router)
app.include_router(interview_feedback_router)
app.include_router(vacancy_knowledge_router)
app.include_router(interview_question_router)
app.include_router(notification_router)
app.include_router(photo_router)
app.include_router(ai_models_router)


@app.exception_handler(RequestValidationError)
async def safe_validation_error(request: Request, exc: RequestValidationError):
    if "/interviews" in request.url.path:
        # Interview forms: say which rule failed (our own messages, never the typed value).
        reasons = [e["msg"].removeprefix("Value error, ") for e in exc.errors() if e.get("type") == "value_error"]
        return JSONResponse({"detail": reasons[0] if reasons else "Check the interview details and try again."}, status_code=422)
    if "/offer" in request.url.path:
        fields = {str(part) for e in exc.errors() for part in e.get("loc", ())}
        hint = ("Check the CC email addresses." if "cc" in fields
                else "Check the salary: numbers only, up to 2 decimal places." if "salary" in fields
                else "Check the offer details and try again.")
        return JSONResponse({"detail": hint}, status_code=422)
    if request.url.path.startswith(("/auth/", "/admin/", "/setup/", "/staff/vacancies", "/staff/jobs", "/applications/", "/candidate/", "/staff/applications/", "/staff/documents", "/staff/candidate-evidence", "/staff/assistant", "/staff/dashboard", "/assessment-invite")):
        return JSONResponse({"detail": "Invalid request data"}, status_code=422)
    return await request_validation_exception_handler(request, exc)


@app.middleware("http")
async def private_response_headers(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith(("/auth/", "/staff/", "/applications/", "/candidate/", "/admin/", "/setup/", "/assessment-invite")):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response
