"""Interview feedback: staff choose the form, fill it in and share personal links; interviewers without a login fill
theirs in through the link, which is sent in a header and scopes every call to their own feedback."""
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Request
from sqlalchemy.orm import Session

from app.core.permissions import require_admin, require_admin_mutation, require_staff
from app.core.security import AuthContext, require_csrf
from app.db.session import get_db_session
from app.schemas.interview_feedback import DecisionChoice, FeedbackEdit, FormChoice, LinkSettings, LinkTarget, StaffFeedbackEdit
from app.services import interview_feedback as service
from app.services.interviews import InterviewError

router = APIRouter(tags=["Interview feedback"])
Identifier = Annotated[int, Path(gt=0)]
LinkToken = Annotated[str, Header(alias="X-Feedback-Link", pattern=r"^[A-Za-z0-9_-]{43}$")]


def mutation(auth: AuthContext = Depends(require_csrf)):
    return require_staff(auth)


def call(fn, *args):
    try:
        return fn(*args)
    except InterviewError as error:
        raise HTTPException(error.status, error.detail) from None


@router.get("/staff/interviews/{interview_id}/feedback")
def view(interview_id: Identifier, auth: AuthContext = Depends(require_staff), db: Session = Depends(get_db_session)):
    """The interview's feedback form, its panel and what the signed-in user may see of each interviewer's feedback."""
    return call(service.view, db, auth, interview_id)


@router.put("/staff/interviews/{interview_id}/feedback/form")
def choose_form(interview_id: Identifier, payload: FormChoice, auth: AuthContext = Depends(mutation),
                db: Session = Depends(get_db_session)):
    return call(service.choose_form, db, auth, interview_id, payload.kind)


@router.post("/staff/interviews/{interview_id}/feedback/decision")
def decide(interview_id: Identifier, payload: DecisionChoice, auth: AuthContext = Depends(mutation),
           db: Session = Depends(get_db_session)):
    """Record the decision after the round: another round, an offer, hold or reject."""
    return call(service.decide, db, auth, interview_id, payload)


@router.put("/staff/interviews/{interview_id}/feedback")
def save(interview_id: Identifier, payload: StaffFeedbackEdit, auth: AuthContext = Depends(mutation),
         db: Session = Depends(get_db_session)):
    """Save or submit one interviewer's feedback: the user's own, or another interviewer's on their behalf."""
    return call(service.save, db, auth, interview_id, payload)


@router.post("/staff/interviews/{interview_id}/feedback/link")
def create_link(interview_id: Identifier, payload: LinkTarget, auth: AuthContext = Depends(mutation),
                db: Session = Depends(get_db_session)):
    """A new personal link to copy; the token is returned once and any earlier link stops working."""
    return call(service.create_link, db, auth, interview_id, payload.interviewer)


@router.post("/staff/interviews/{interview_id}/feedback/link/email")
def email_link(interview_id: Identifier, payload: LinkTarget, request: Request, auth: AuthContext = Depends(mutation),
               db: Session = Depends(get_db_session)):
    # require_csrf has checked Origin against the configured origins, so it is safe to build the link from.
    return call(service.email_link, db, auth, interview_id, payload.interviewer, request.headers["origin"])


@router.post("/staff/interviews/{interview_id}/feedback/link/revoke")
def revoke_link(interview_id: Identifier, payload: LinkTarget, auth: AuthContext = Depends(mutation),
                db: Session = Depends(get_db_session)):
    return call(service.revoke_link, db, auth, interview_id, payload.interviewer)


@router.get("/interview-feedback")
def public_view(x_feedback_link: LinkToken, db: Session = Depends(get_db_session)):
    return call(service.public_view, db, x_feedback_link)


@router.put("/interview-feedback")
def public_save(payload: FeedbackEdit, x_feedback_link: LinkToken, db: Session = Depends(get_db_session)):
    return call(service.public_save, db, x_feedback_link, payload)


@router.get("/admin/feedback-links", dependencies=[Depends(require_admin)])
def link_settings(db: Session = Depends(get_db_session)):
    """How long new personal feedback links work, set by admins for the whole company."""
    return service.link_settings_view(db)


@router.put("/admin/feedback-links")
def save_link_settings(payload: LinkSettings, auth: AuthContext = Depends(require_admin_mutation),
                       db: Session = Depends(get_db_session)):
    return call(service.save_link_settings, db, auth, payload.days)
