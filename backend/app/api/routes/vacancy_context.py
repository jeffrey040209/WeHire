"""Optional project-document context for assigned vacancy drafts.

Uploads, indexing and retries reuse the private document library endpoints; these routes only
manage which of the caller's documents a vacancy draft references.
"""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy.orm import Session

from app.core.permissions import require_staff
from app.core.security import AuthContext, require_csrf
from app.db.session import get_db_session
from app.schemas.vacancy_context import ContextSelectionInput
from app.services import vacancies, vacancy_context as service

router = APIRouter(prefix="/staff/vacancies/{vacancy_id}/versions/{version_id}/context-documents",
    tags=["vacancy project context"], dependencies=[Depends(require_staff)])
RecordId = Annotated[int, Path(gt=0)]


def mutation(auth: AuthContext = Depends(require_csrf)):
    return require_staff(auth)


def call(operation, *args, **kwargs):
    try:
        return operation(*args, **kwargs)
    except (service.ContextError, vacancies.VacancyError) as error:
        raise HTTPException(error.status, error.detail) from None


def scope(db, vacancy_id, version_id, user_id, *, lock=False):
    # Assignment scope first: unassigned staff get 404 before any document lookup.
    vacancy = call(vacancies.scoped, db, vacancy_id, user_id, lock=lock)
    return vacancy, call(vacancies.get_version, db, vacancy, version_id)


@router.get("")
def listing(vacancy_id: RecordId, version_id: RecordId, auth: AuthContext = Depends(require_staff),
            db: Session = Depends(get_db_session)):
    vacancy, record = scope(db, vacancy_id, version_id, auth.user.id)
    return service.listing(db, vacancy, record, auth.user.id)


@router.post("")
def select(vacancy_id: RecordId, version_id: RecordId, payload: ContextSelectionInput,
           auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    vacancy, record = scope(db, vacancy_id, version_id, auth.user.id, lock=True)
    return call(service.select, db, vacancy, record, payload.document_id, auth.user.id)


@router.delete("/{selection_id}")
def remove(vacancy_id: RecordId, version_id: RecordId, selection_id: RecordId,
           auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    vacancy, record = scope(db, vacancy_id, version_id, auth.user.id, lock=True)
    return call(service.remove, db, vacancy, record, selection_id, auth.user.id)


@router.post("/{selection_id}/use-latest")
def use_latest(vacancy_id: RecordId, version_id: RecordId, selection_id: RecordId,
               auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    vacancy, record = scope(db, vacancy_id, version_id, auth.user.id, lock=True)
    return call(service.use_latest, db, vacancy, record, selection_id, auth.user.id)
