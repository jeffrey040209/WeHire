"""Token-authorised, one-time administrator setup; not public registration."""
import hmac

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import client_ip, consume_login_limits, require_trusted_origin
from app.crud import identity as _persistence
from app.db.session import get_db_session
from app.services import setup

router = APIRouter(prefix="/setup", tags=["initial setup"])


class SetupInput(BaseModel):
    token: SecretStr
    email: str = Field(max_length=254)
    password: SecretStr = Field(min_length=6, max_length=128)


def configured_token() -> str:
    value = get_settings().bootstrap_token
    return value.get_secret_value() if value is not None else ""


@router.get("/status")
def status(db: Session = Depends(get_db_session)) -> dict:
    completed = setup.completed(db)
    enabled = _persistence.setup_state(db) is not None and len(configured_token()) >= 32 and not completed
    return {"enabled": enabled, "completed": completed}


@router.post("/admin", status_code=201, dependencies=[Depends(require_trusted_origin)])
def create_first_admin(payload: SetupInput, request: Request, db: Session = Depends(get_db_session)) -> dict:
    consume_login_limits(db, "initial-administrator-setup", client_ip(request))
    expected = configured_token()
    if len(expected) < 32 or not hmac.compare_digest(expected.encode(), payload.token.get_secret_value().encode()):
        raise HTTPException(403, "Initial setup is unavailable or the setup key is invalid")
    try:
        user = setup.create_first_admin(db, payload.email, payload.password.get_secret_value())
    except setup.SetupError as error:
        raise HTTPException(error.status, str(error)) from None
    return {"id": user.id, "email": user.email}
