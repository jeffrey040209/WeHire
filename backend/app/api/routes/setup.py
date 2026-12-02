"""Token-authorised, one-time administrator setup; not public registration."""
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.crud import identity as _persistence
import hmac

from email_validator import EmailNotValidError
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, SecretStr

from app.core.config import get_settings
from app.core.security import client_ip, consume_login_limits, normalize_email, now, password_hasher, require_trusted_origin
from app.db.session import get_db_session
from app.services.identity import add_role

router = APIRouter(prefix="/setup", tags=["initial setup"])


class SetupInput(BaseModel):
    token: SecretStr
    email: str = Field(max_length=254)
    password: SecretStr = Field(min_length=6, max_length=128)


def configured_token() -> str:
    value = get_settings().bootstrap_token
    return value.get_secret_value() if value is not None else ""


def has_admin_history(db: Session) -> bool:
    return _persistence.administrator_history_id(db) is not None


@router.get("/status")
def status(db: Session = Depends(get_db_session)) -> dict:
    state = _persistence.setup_state(db)
    completed = state is not None and (state.completed_at is not None or state.deleted_at is not None)
    completed = completed or has_admin_history(db)
    return {"enabled": bool(state is not None and len(configured_token()) >= 32 and not completed), "completed": completed}


@router.post("/admin", status_code=201, dependencies=[Depends(require_trusted_origin)])
def create_first_admin(payload: SetupInput, request: Request, db: Session = Depends(get_db_session)) -> dict:
    consume_login_limits(db, "initial-administrator-setup", client_ip(request))
    expected = configured_token()
    if len(expected) < 32 or not hmac.compare_digest(expected.encode(), payload.token.get_secret_value().encode()):
        raise HTTPException(403, "Initial setup is unavailable or the setup key is invalid")
    # Lock a seeded singleton, not an absent user row, to serialize concurrent setup.
    state = _persistence.lock_setup_state(db)
    if state is None:
        raise HTTPException(503, "Apply database migrations before initial setup")
    if state.completed_at is not None or state.deleted_at is not None or has_admin_history(db):
        raise HTTPException(409, "Initial setup has already been completed")
    try:
        email = normalize_email(payload.email)
    except EmailNotValidError:
        raise HTTPException(422, "Enter a valid email address") from None
    if _persistence.reserved_email_id(db, email) is not None:
        raise HTTPException(409, "Account already exists; use a new administrator account email")
    user = _persistence.make_user(email=email, password_hash=password_hasher.hash(payload.password.get_secret_value()))
    _persistence.add_record(db, user)
    db.flush()
    add_role(db, user, "hr")
    _persistence.add_record(db, _persistence.make_administrator(user_id=user.id))
    _persistence.assign_value(state, ('completed_at',), now())
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Setup could not be completed; refresh and try again") from None
    return {"id": user.id, "email": user.email}
