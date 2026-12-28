"""Discovery runs, shared by the staff on the vacancy; each viewer still needs target AND source assignments."""
from typing import Annotated, Literal
from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query
from sqlalchemy.orm import Session
from app.core.permissions import require_staff
from app.core.security import AuthContext, require_csrf
from app.db.session import get_db_session
from app.schemas.discovery import DiscoveryRequest
from app.services import discovery, jobs

router = APIRouter(prefix="/staff/vacancies/{vacancy_id}/discovery-runs", tags=["Potential candidates"])
vacancies_router = APIRouter(prefix="/staff/discovery-vacancies", tags=["Potential candidates"])
Identifier = Annotated[int, Path(gt=0)]


def mutation(auth: AuthContext = Depends(require_csrf)):
    return require_staff(auth)


def call(fn, *args, **kwargs):
    try: return fn(*args, **kwargs)
    except jobs.JobError as error: raise HTTPException(error.status, error.detail) from None


@router.post("", status_code=202)
def refresh(vacancy_id: Identifier, payload: DiscoveryRequest,
            idempotency_key: Annotated[str, Header(min_length=8, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")],
            auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    return call(discovery.enqueue, db, auth.user.id, vacancy_id, payload.configuration_id, idempotency_key)


@router.get("")
def history(vacancy_id: Identifier, configuration_id: Annotated[int, Query(gt=0)],
            before_id: Annotated[int | None, Query(gt=0)] = None,
            auth: AuthContext = Depends(require_staff), db: Session = Depends(get_db_session)):
    return call(discovery.listing, db, auth.user.id, vacancy_id, configuration_id, before_id)


@router.get("/{run_id}")
def detail(vacancy_id: Identifier, run_id: Identifier,
           category: Literal["strong_potential", "potential_fit", "limited_fit"] | None = None,
           auth: AuthContext = Depends(require_staff), db: Session = Depends(get_db_session)):
    return call(discovery.detail, db, auth.user.id, vacancy_id, run_id, category)


@vacancies_router.get("")
def matchable(auth: AuthContext = Depends(require_staff), db: Session = Depends(get_db_session)):
    return call(discovery.matchable, db, auth.user.id)
