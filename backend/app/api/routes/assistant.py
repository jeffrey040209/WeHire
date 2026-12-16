"""Private staff chat endpoints and deterministic dashboard metrics."""

from typing import Annotated
from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query
from sqlalchemy.orm import Session
from app.core.security import AuthContext, require_csrf
from app.core.permissions import require_staff
from app.db.session import get_db_session
from app.schemas.assistant import ConfirmInput, MessageInput, MetricsInput
from app.services import assistant, assistant_actions, dashboard, jobs

router = APIRouter(prefix="/staff", tags=["Staff assistant and dashboard"])
Identifier = Annotated[int, Path(gt=0)]
Key = Annotated[
    str, Header(min_length=8, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")
]


def mutation(auth: AuthContext = Depends(require_csrf)):
    return require_staff(auth)


def call(operation, *args):
    try:
        return operation(*args)
    except jobs.JobError as error:
        raise HTTPException(error.status, error.detail) from None


@router.post("/assistant/conversations", status_code=201)
def create(
    auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)
):
    return call(assistant.create, db, auth.user.id)


@router.get("/assistant/conversations")
def conversations(
    limit: int = Query(20, ge=1, le=50),
    offset: int = Query(0, ge=0, le=10000),
    auth: AuthContext = Depends(require_staff),
    db: Session = Depends(get_db_session),
):
    return call(assistant.listing, db, auth.user.id, limit, offset)


@router.get("/assistant/conversations/{conversation_id}/messages")
def history(
    conversation_id: Identifier,
    limit: int = Query(50, ge=1, le=50),
    before_id: int | None = Query(None, gt=0),
    auth: AuthContext = Depends(require_staff),
    db: Session = Depends(get_db_session),
):
    return call(assistant.history, db, auth.user.id, conversation_id, limit, before_id)


@router.post("/assistant/conversations/{conversation_id}/messages", status_code=202)
def message(
    conversation_id: Identifier,
    payload: MessageInput,
    idempotency_key: Key,
    auth: AuthContext = Depends(mutation),
    db: Session = Depends(get_db_session),
):
    return call(
        assistant.enqueue, db, auth.user.id, conversation_id, payload, idempotency_key
    )


@router.get("/assistant/jobs/{job_id}")
def status(
    job_id: Identifier,
    auth: AuthContext = Depends(require_staff),
    db: Session = Depends(get_db_session),
):
    return call(assistant.job_status, db, auth.user.id, job_id)


@router.post("/assistant/jobs/{job_id}/stop")
def stop(
    job_id: Identifier,
    auth: AuthContext = Depends(mutation),
    db: Session = Depends(get_db_session),
):
    return call(assistant.stop, db, auth.user.id, job_id)


@router.get("/assistant/actions/{action_id}")
def read_action(
    action_id: Identifier,
    auth: AuthContext = Depends(require_staff),
    db: Session = Depends(get_db_session),
):
    """A card with the live state of the work it started; polled while that work runs."""
    return call(assistant_actions.read, db, auth.user.id, action_id)


@router.post("/assistant/actions/{action_id}/confirm")
def confirm_action(
    action_id: Identifier,
    payload: ConfirmInput,
    auth: AuthContext = Depends(mutation),
    db: Session = Depends(get_db_session),
):
    """Execute a prepared card through the same domain service as the staff UI."""
    return call(assistant_actions.confirm, db, auth, action_id, payload)


@router.post("/assistant/actions/{action_id}/dismiss")
def dismiss_action(
    action_id: Identifier,
    auth: AuthContext = Depends(mutation),
    db: Session = Depends(get_db_session),
):
    return call(assistant_actions.dismiss, db, auth.user.id, action_id)


@router.get("/dashboard/metrics")
def metrics(
    filters: Annotated[MetricsInput, Query()],
    auth: AuthContext = Depends(require_staff),
    db: Session = Depends(get_db_session),
):
    return call(dashboard.metrics, db, auth.user.id, filters)
