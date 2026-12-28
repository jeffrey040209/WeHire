"""The staff hiring pipeline board (read-only; moves use the decision and interview endpoints)."""
from typing import Annotated
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from app.core.permissions import require_staff
from app.core.security import AuthContext
from app.db.session import get_db_session
from app.services import pipeline

router = APIRouter(prefix="/staff/pipeline", tags=["Pipeline"])


@router.get("")
def board(vacancy_id: Annotated[int | None, Query(gt=0)] = None,
          auth: AuthContext = Depends(require_staff), db: Session = Depends(get_db_session)):
    return pipeline.board(db, auth.user.id, vacancy_id)
