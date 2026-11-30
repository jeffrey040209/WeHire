"""Assigned staff generation/revision/review APIs; existing HR approval stays separate."""
from typing import Annotated
from fastapi import APIRouter, Depends, Header, HTTPException, Path
from sqlalchemy.orm import Session
from app.core.permissions import require_staff
from app.core.security import AuthContext, require_csrf
from app.db.session import get_db_session
from app.schemas.scorecard import GenerationRequest, ApplyRequest
from app.services import jobs, scorecards, vacancies

router = APIRouter(prefix="/staff/vacancies/{vacancy_id}/versions/{version_id}/scorecard-jobs", tags=["AI scorecards"])
Identifier = Annotated[int, Path(gt=0)]
Key = Annotated[str, Header(min_length=8, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")]


def mutation(auth: AuthContext = Depends(require_csrf)):
    return require_staff(auth)


def call(operation, *args):
    try:
        return operation(*args)
    except (jobs.JobError, vacancies.VacancyError) as error:
        raise HTTPException(error.status, error.detail) from None


@router.post("", status_code=202)
def generate(vacancy_id: Identifier, version_id: Identifier, payload: GenerationRequest, idempotency_key: Key,
             auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    return call(scorecards.enqueue, db, auth, vacancy_id, version_id, payload, idempotency_key)


@router.get("")
def proposals(vacancy_id: Identifier, version_id: Identifier,
              auth: AuthContext = Depends(require_staff), db: Session = Depends(get_db_session)):
    return call(scorecards.list_jobs, db, auth, vacancy_id, version_id)


@router.post("/{job_id}/apply")
def apply(vacancy_id: Identifier, version_id: Identifier, job_id: Identifier, payload: ApplyRequest,
          auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    return call(scorecards.apply, db, auth, vacancy_id, version_id, job_id, payload)
