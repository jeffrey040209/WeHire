"""Candidate profiles: people from external vacancies, as read from their resumes (read-only)."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy.orm import Session

from app.core.permissions import require_staff
from app.core.security import AuthContext
from app.db.session import get_db_session
from app.services import candidate_profiles

router = APIRouter(tags=["Candidate profiles"])


@router.get("/staff/candidates")
def listing(auth: AuthContext = Depends(require_staff), db: Session = Depends(get_db_session)):
    """One row per person screened for the external vacancies the user is assigned to."""
    return candidate_profiles.listing(db, auth)


@router.get("/staff/candidates/{application_id}")
def profile(application_id: Annotated[int, Path(gt=0)], auth: AuthContext = Depends(require_staff),
            db: Session = Depends(get_db_session)):
    """The person behind an application: jobs, education, skills, projects, links and every vacancy they were screened for."""
    try:
        return candidate_profiles.profile(db, auth, application_id)
    except candidate_profiles.ProfileError as error:
        raise HTTPException(error.status, error.detail) from None
