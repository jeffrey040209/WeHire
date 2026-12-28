from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.permissions import require_staff
from app.core.security import AuthContext, require_csrf
from app.db.session import get_db_session
from app.services import audit, notifications

router = APIRouter(prefix="/staff/notifications", tags=["Staff notifications"])


class SeenInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # The newest application shown, and the newest time of the other kinds shown.
    last_id: int = Field(default=0, ge=0, strict=True)
    seen_at: datetime | None = None


class PreferencesInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    muted: list[Literal["application", "interview", "feedback", "decision"]] = Field(max_length=4)


def mutation(auth: AuthContext = Depends(require_csrf)):
    return require_staff(auth)


@router.get("")
def feed(limit: int = Query(default=12, ge=0, le=50), auth: AuthContext = Depends(require_staff),
         db: Session = Depends(get_db_session)) -> dict:
    return notifications.feed(db, auth.user.id, limit)


@router.post("/seen")
def seen(payload: SeenInput, auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)) -> dict:
    return {"unread": notifications.mark_seen(db, auth.user.id, payload.last_id, payload.seen_at)}


@router.get("/preferences")
def preferences(auth: AuthContext = Depends(require_staff), db: Session = Depends(get_db_session)) -> dict:
    return {"muted": notifications.muted(db, auth.user.id)}


@router.put("/preferences")
def save_preferences(payload: PreferencesInput, auth: AuthContext = Depends(mutation),
                     db: Session = Depends(get_db_session)) -> dict:
    audit.record(db, "account.notifications_updated", actor_id=auth.user.id)
    return {"muted": notifications.set_muted(db, auth.user.id, payload.muted)}
