from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query
from sqlalchemy.orm import Session

from app.core.permissions import require_staff
from app.core.security import AuthContext, require_csrf
from app.db.session import get_db_session
from app.schemas.review import RecommendationRequest, DecisionRequest, LevelRequest
from app.schemas.quality import QualityRequest
from app.services import review, jobs, documents, eligibility, quality

router = APIRouter(tags=["Screening review"])

Identifier = Annotated[int, Path(gt=0)]
Key = Annotated[
    str,
    Header(min_length=8, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$"),
]


def mutation(auth: AuthContext = Depends(require_csrf)):
    return require_staff(auth)


def call(fn, *args):
    try:
        return fn(*args)
    except (
        jobs.JobError,
        documents.DocumentError,
        eligibility.EligibilityError,
    ) as error:
        raise HTTPException(error.status, error.detail) from None


@router.get("/staff/vacancies/{vacancy_id}/review-queue")
def queue(
    vacancy_id: Identifier,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
    auth: AuthContext = Depends(require_staff),
    db: Session = Depends(get_db_session),
):
    return call(review.queue, db, auth, vacancy_id, limit, offset)


@router.get("/staff/applications/{application_id}/review")
def detail(
    application_id: Identifier,
    auth: AuthContext = Depends(require_staff),
    db: Session = Depends(get_db_session),
):
    return call(review.view, db, auth, application_id)


@router.post(
    "/staff/applications/{application_id}/recommendation-jobs",
    status_code=202,
)
def enqueue(
    application_id: Identifier,
    payload: RecommendationRequest,
    idempotency_key: Key,
    auth: AuthContext = Depends(mutation),
    db: Session = Depends(get_db_session),
):
    return call(
        review.enqueue,
        db,
        auth,
        application_id,
        payload,
        idempotency_key,
    )


@router.post(
    "/staff/applications/{application_id}/quality-jobs",
    status_code=202,
)
def validate(
    application_id: Identifier,
    payload: QualityRequest,
    idempotency_key: Key,
    auth: AuthContext = Depends(mutation),
    db: Session = Depends(get_db_session),
):
    """Queue a quality validation of one recommendation (manual runs never auto-rerun)."""
    return call(
        quality.enqueue,
        db,
        auth,
        application_id,
        payload,
        idempotency_key,
    )


@router.post("/staff/applications/{application_id}/level", status_code=202)
def change_level(
    application_id: Identifier,
    payload: LevelRequest,
    idempotency_key: Key,
    auth: AuthContext = Depends(mutation),
    db: Session = Depends(get_db_session),
):
    """Score a multi-level application against another level the vacancy hires for."""
    return call(review.change_level, db, auth, application_id, payload, idempotency_key)


@router.post("/staff/applications/{application_id}/level-comparisons", status_code=202)
def compare_level(
    application_id: Identifier,
    payload: LevelRequest,
    idempotency_key: Key,
    auth: AuthContext = Depends(mutation),
    db: Session = Depends(get_db_session),
):
    """Also score a multi-level application against another level, keeping its current result and level."""
    return call(review.compare_level, db, auth, application_id, payload, idempotency_key)


@router.post("/staff/applications/{application_id}/decisions")
def decide(
    application_id: Identifier,
    payload: DecisionRequest,
    idempotency_key: Key,
    auth: AuthContext = Depends(mutation),
    db: Session = Depends(get_db_session),
):
    return call(
        review.decide,
        db,
        auth,
        application_id,
        payload,
        idempotency_key,
    )
