"""Owned built-in DISC questionnaire; mutations retain candidate authorization and CSRF."""
from typing import Annotated
from fastapi import Body, APIRouter, Depends, Header, HTTPException, Path, Response
from sqlalchemy.orm import Session
from app.core.permissions import require_candidate
from app.core.security import AuthContext, require_csrf
from app.db.session import get_db_session
from app.schemas.disc import DiscDraftInput, DiscSubmissionInput
from app.schemas.disc_report import DiscReportRequest
from app.services import disc_questionnaire as service, documents, application_context, jobs

router = APIRouter(tags=["Built-in DISC"])
Id = Annotated[int, Path(gt=0)]
Key = Annotated[str, Header(min_length=8, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")]


def mutation(auth: AuthContext = Depends(require_csrf)):
    return require_candidate(auth)


def call(operation, *args):
    try:
        return operation(*args)
    except (documents.DocumentError, application_context.ContextError, jobs.JobError) as error:
        raise HTTPException(error.status, error.detail) from None


@router.get("/applications/{application_id}/disc-questionnaire")
def questionnaire(application_id: Id, auth: AuthContext = Depends(require_candidate), db: Session = Depends(get_db_session)):
    return call(service.view, db, application_id, auth.user.id)


@router.put("/applications/{application_id}/disc-questionnaire/draft")
def save_draft(application_id: Id, payload: DiscDraftInput, auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    return call(service.save_draft, db, application_id, auth.user.id, payload)


@router.post("/applications/{application_id}/disc-questionnaire/submissions", status_code=201)
def submit(application_id: Id, payload: DiscSubmissionInput, idempotency_key: Key, response: Response,
           auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    result = call(service.submit, db, application_id, auth.user.id, payload, idempotency_key)
    response.status_code = 200 if result["replayed"] else 201
    return result


@router.post("/applications/{application_id}/disc-questionnaire/report-jobs", status_code=202)
def request_report(application_id: Id, idempotency_key: Key, payload: DiscReportRequest = Body(default=DiscReportRequest()),
                   auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    return call(service.request_report,db,application_id,auth.user.id,idempotency_key)
