"""Technical interview question bank per vacancy: questions for each technical criterion of each level."""
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Path
from sqlalchemy.orm import Session

from app.core.permissions import require_staff
from app.core.security import AuthContext, require_csrf
from app.db.session import get_db_session
from app.schemas.interview_questions import BankEdit, WriteRequest
from app.services import interview_questions as service
from app.services.interview_competencies import InterviewSetupError

router = APIRouter(tags=["Interview questions"])
Identifier = Annotated[int, Path(gt=0)]


def mutation(auth: AuthContext = Depends(require_csrf)):
    return require_staff(auth)


def call(fn, *args):
    try:
        return fn(*args)
    except InterviewSetupError as error:
        raise HTTPException(error.status, error.detail) from None


@router.get("/staff/question-bank")
def overview(auth: AuthContext = Depends(require_staff), db: Session = Depends(get_db_session)):
    """The Question Bank page's vacancies with how many technical and behavioural questions each has."""
    return service.overview(db, auth)


@router.get("/staff/vacancies/{vacancy_id}/interview-questions")
def view(vacancy_id: Identifier, auth: AuthContext = Depends(require_staff), db: Session = Depends(get_db_session)):
    """The technical questions of every level of the role."""
    return call(service.view, db, auth, vacancy_id)


@router.put("/staff/vacancies/{vacancy_id}/interview-questions")
def save(vacancy_id: Identifier, payload: BankEdit, auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    """Save the questions of one level as edited."""
    return call(service.save, db, auth, vacancy_id, payload)


@router.post("/staff/vacancies/{vacancy_id}/interview-questions/write", status_code=202)
def write(vacancy_id: Identifier, payload: WriteRequest, auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session),
          idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key", min_length=8, max_length=128)] = None):
    """Queue one AI call that writes the questions of one level, once the role configuration is approved."""
    return call(service.enqueue, db, auth, vacancy_id, payload, idempotency_key)
