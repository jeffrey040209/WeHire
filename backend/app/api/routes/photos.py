"""Candidate photos from resumes for staff views. Never used by screening, scoring or AI."""
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Response
from sqlalchemy.orm import Session

from app.core.permissions import require_admin, require_staff
from app.core.security import AuthContext
from app.db.session import get_db_session
from app.services import documents, resume_photos

router = APIRouter(tags=["Candidate photos"])
Identifier = Annotated[int, Path(gt=0)]


def reply(image):
    if image is None:
        return Response(status_code=404)
    return Response(content=image, media_type="image/jpeg")


@router.get("/staff/applications/{application_id}/photo")
def staff_photo(application_id: Identifier, auth: AuthContext = Depends(require_staff), db: Session = Depends(get_db_session)):
    try:
        documents.owned(db, application_id, auth.user.id, staff=True)   # assigned vacancies only
    except documents.DocumentError:
        return reply(None)
    return reply(resume_photos.for_application(db, application_id))


@router.get("/admin/applications/{application_id}/photo")
def admin_photo(application_id: Identifier, auth: AuthContext = Depends(require_admin), db: Session = Depends(get_db_session)):
    return reply(resume_photos.for_application(db, application_id))
