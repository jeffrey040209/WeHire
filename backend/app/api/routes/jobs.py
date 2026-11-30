"""Minimal staff-only development enqueue/status APIs; no candidate tracking UI."""
from typing import Annotated
from fastapi import APIRouter, Depends, Header, HTTPException, Path
from sqlalchemy.orm import Session

from app.core.permissions import require_staff
from app.core.security import AuthContext, require_csrf
from app.db.session import get_db_session
from app.schemas.jobs import EnqueueJobInput
from app.services import jobs

router = APIRouter(prefix="/staff/jobs", tags=["background jobs"], dependencies=[Depends(require_staff)])


def mutation(auth: AuthContext = Depends(require_csrf)):
    return require_staff(auth)


def call(operation, *args):
    try:
        return operation(*args)
    except jobs.JobError as error:
        raise HTTPException(error.status, error.detail) from None


@router.post("", status_code=202)
def enqueue(payload: EnqueueJobInput,
            idempotency_key: Annotated[str, Header(min_length=8, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")],
            auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    return call(jobs.enqueue, db, auth, payload, idempotency_key)


@router.get("/{job_id}")
def status(job_id: Annotated[int, Path(gt=0)], auth: AuthContext = Depends(require_staff), db: Session = Depends(get_db_session)):
    return call(jobs.status, db, auth, job_id)
