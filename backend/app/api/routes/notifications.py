from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.permissions import require_staff
from app.core.security import AuthContext, require_csrf
from app.db.session import get_db_session
from app.services import notifications

router = APIRouter(prefix="/staff/notifications", tags=["Staff notifications"])


class SeenInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    last_id: int = Field(ge=0, strict=True)


def mutation(auth: AuthContext = Depends(require_csrf)):
    return require_staff(auth)


@router.get("")
def feed(limit: int = Query(default=12, ge=0, le=50), auth: AuthContext = Depends(require_staff),
         db: Session = Depends(get_db_session)) -> dict:
    return notifications.feed(db, auth.user.id, limit)


@router.post("/seen")
def seen(payload: SeenInput, auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)) -> dict:
    return {"unread": notifications.mark_seen(db, auth.user.id, payload.last_id)}
