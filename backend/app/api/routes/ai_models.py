"""Tools → Models: which AI model the workspace uses. Every staff member sees it; admins change it."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.permissions import require_staff
from app.core.security import AuthContext, require_csrf
from app.db.session import get_db_session
from app.schemas.ai_models import ModelChoice, ModelOptions
from app.services import ai_models as service

router = APIRouter(tags=["AI models"])


def mutation(auth: AuthContext = Depends(require_csrf)):
    return require_staff(auth)


@router.get("/staff/ai-models")
def view(fresh: bool = False, auth: AuthContext = Depends(require_staff), db: Session = Depends(get_db_session)):
    """The models the AI endpoint offers and the one in use; fresh=true reads the list again."""
    return service.view(db, auth, fresh=fresh)


def call(fn, *args):
    try:
        return fn(*args)
    except service.ModelChoiceError as error:
        raise HTTPException(error.status, error.detail) from None


@router.put("/staff/ai-models")
def save(payload: ModelChoice, auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    return call(service.save, db, auth, payload.model)


@router.put("/staff/ai-models/options")
def save_options(payload: ModelOptions, auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    """One model's temperature and longest reply; both empty goes back to the server defaults."""
    return call(service.save_options, db, auth, payload.model, payload.temperature, payload.max_tokens)
