"""Interview competencies per vacancy (HR / culture) and the company defaults."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy.orm import Session

from app.core.permissions import require_admin, require_admin_mutation, require_staff
from app.core.security import AuthContext, require_csrf
from app.db.session import get_db_session
from app.schemas.interview_competencies import CompetencyDefaults, CompetenciesApprove, CompetenciesEdit
from app.services import interview_competencies as service

router = APIRouter(tags=["Interview competencies"])
Identifier = Annotated[int, Path(gt=0)]


def mutation(auth: AuthContext = Depends(require_csrf)):
    return require_staff(auth)


def call(fn, *args):
    try:
        return fn(*args)
    except service.InterviewSetupError as error:
        raise HTTPException(error.status, error.detail) from None


@router.get("/staff/vacancies/{vacancy_id}/interview-competencies")
def view(vacancy_id: Identifier, auth: AuthContext = Depends(require_staff), db: Session = Depends(get_db_session)):
    """The vacancy's interview competencies; before the first save, the company's defaults."""
    return call(service.view, db, auth, vacancy_id)


@router.put("/staff/vacancies/{vacancy_id}/interview-competencies")
def save(vacancy_id: Identifier, payload: CompetenciesEdit, auth: AuthContext = Depends(mutation),
         db: Session = Depends(get_db_session)):
    """Save the competencies as edited; they go back to draft until approved."""
    return call(service.save, db, auth, vacancy_id, payload)


@router.post("/staff/vacancies/{vacancy_id}/interview-competencies/approve")
def approve(vacancy_id: Identifier, payload: CompetenciesApprove, auth: AuthContext = Depends(mutation),
            db: Session = Depends(get_db_session)):
    return call(service.approve, db, auth, vacancy_id, payload.revision)


@router.get("/admin/interview-competencies", dependencies=[Depends(require_admin)])
def defaults(db: Session = Depends(get_db_session)):
    """The default HR / culture competencies new vacancies start from."""
    return service.defaults_view(db)


@router.put("/admin/interview-competencies")
def save_defaults(payload: CompetencyDefaults, auth: AuthContext = Depends(require_admin_mutation),
                  db: Session = Depends(get_db_session)):
    return call(service.save_defaults, db, auth, payload)
