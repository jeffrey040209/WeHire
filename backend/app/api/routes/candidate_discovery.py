"""Staff-only Part 1 preview. Target assignment never broadens source-candidate access."""
from typing import Annotated
from fastapi import APIRouter, Depends, Header, HTTPException, Path
from sqlalchemy.orm import Session
from app.core.permissions import require_staff
from app.core.security import AuthContext, require_csrf
from app.db.session import get_db_session
from app.schemas.candidate_discovery import CandidatePreviewRequest
from app.services import candidate_discovery, jobs
from app.services.document_processing import ProcessingError
from app.workers.handlers import TaskTimedOut, TransientTaskError

router = APIRouter(prefix="/staff", tags=["Candidate discovery"])
Identifier = Annotated[int, Path(gt=0)]


def mutation(auth: AuthContext = Depends(require_csrf)):
    return require_staff(auth)


def call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except jobs.JobError as error:
        raise HTTPException(error.status, error.detail) from None
    except (ProcessingError, TimeoutError, TaskTimedOut, TransientTaskError):
        raise HTTPException(502, "Candidate retrieval/indexing model processing failed") from None


@router.post("/vacancies/{vacancy_id}/candidate-discovery/retrieval-preview")
def preview(vacancy_id: Identifier, payload: CandidatePreviewRequest,
            auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    return call(candidate_discovery.retrieve, db, auth.user.id, vacancy_id, payload)


@router.post("/candidate-evidence/{extraction_id}/index-jobs", status_code=202)
def reindex(extraction_id: Identifier,
            idempotency_key: Annotated[str, Header(min_length=8, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")],
            auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    return call(candidate_discovery.enqueue, db, auth.user.id, extraction_id, idempotency_key, commit=True)
