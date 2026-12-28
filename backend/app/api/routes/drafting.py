"""Assigned-staff drafting APIs; explicit review and application."""
from typing import Annotated, Literal
from fastapi import APIRouter, Depends, Header, HTTPException, Path
from sqlalchemy.orm import Session
from app.core.permissions import require_staff
from app.core.security import AuthContext, require_csrf
from app.db.session import get_db_session
from app.schemas.drafting import DraftRequest, ReviewRequest, ApplyVacancyRequest
from app.schemas.job_ad_import import ImportRequest
from app.services import drafting, jobs, vacancies, vacancy_context, application_context, job_ad_import

router = APIRouter(prefix="/staff/vacancies/{vacancy_id}/versions/{version_id}/drafting", tags=["AI drafting"])
Identifier = Annotated[int, Path(gt=0)]
Kind = Literal["vacancy", "interview"]
Key = Annotated[str, Header(min_length=8, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")]


def mutation(auth: AuthContext = Depends(require_csrf)):
    return require_staff(auth)


def call(operation, *args):
    try:
        return operation(*args)
    except (jobs.JobError, vacancies.VacancyError, vacancy_context.ContextError, application_context.ContextError) as error:
        raise HTTPException(error.status, error.detail) from None


@router.post("/job-ad/jobs", status_code=202)
def import_job_ad(vacancy_id: Identifier, version_id: Identifier, payload: ImportRequest, idempotency_key: Key,
                  auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    """Read a pasted job ad into role form values; the draft itself is not changed."""
    return call(job_ad_import.enqueue, db, auth, vacancy_id, version_id, payload, idempotency_key)


@router.get("/job-ad/jobs/{job_id}")
def job_ad_status(vacancy_id: Identifier, version_id: Identifier, job_id: Identifier,
                  auth: AuthContext = Depends(require_staff), db: Session = Depends(get_db_session)):
    return call(job_ad_import.view, db, auth, call(job_ad_import.record, db, auth, vacancy_id, version_id, job_id))


@router.get("/unsaved")
def unsaved(vacancy_id: Identifier, version_id: Identifier, auth: AuthContext = Depends(require_staff),
            db: Session = Depends(get_db_session)):
    """AI drafts of this version that finished but were never saved; approval warns about them."""
    return call(drafting.unsaved, db, auth, vacancy_id, version_id)


@router.post("/{kind}/jobs", status_code=202)
def generate(vacancy_id: Identifier, version_id: Identifier, kind: Kind, payload: DraftRequest, idempotency_key: Key,
             auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    return call(drafting.enqueue, db, auth, vacancy_id, version_id, kind, payload, idempotency_key)


@router.get("/{kind}/jobs")
def history(vacancy_id: Identifier, version_id: Identifier, kind: Kind,
            auth: AuthContext = Depends(require_staff), db: Session = Depends(get_db_session)):
    call(drafting.source, db, auth.user.id, vacancy_id, version_id, kind)
    return {"items": [drafting.view(db, auth, job) for job in drafting.store.recent(db, vacancy_id, version_id, kind)
                      if drafting.visible(db, job, auth.user.id)]}


@router.get("/{kind}/jobs/{job_id}")
def status(vacancy_id: Identifier, version_id: Identifier, kind: Kind, job_id: Identifier,
           auth: AuthContext = Depends(require_staff), db: Session = Depends(get_db_session)):
    _, _, job = call(drafting.record, db, auth, vacancy_id, version_id, kind, job_id)
    return call(drafting.view, db, auth, job)


@router.post("/vacancy/jobs/{job_id}/apply")
def apply(vacancy_id: Identifier, version_id: Identifier, job_id: Identifier, payload: ApplyVacancyRequest,
          auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    return call(drafting.apply, db, auth, vacancy_id, version_id, job_id, payload)


@router.post("/interview/jobs/{job_id}/save")
def save(vacancy_id: Identifier, version_id: Identifier, job_id: Identifier, payload: ReviewRequest,
         auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    return call(drafting.save_interviews, db, auth, vacancy_id, version_id, job_id, payload)


@router.post("/prepare")
def prepare(vacancy_id: Identifier, version_id: Identifier, payload: ReviewRequest,
            auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    return call(drafting.prepare, db, auth, vacancy_id, version_id, payload)
