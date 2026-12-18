"""Account-free assessment access. The bearer credential scopes every operation."""
from typing import Annotated
from fastapi import APIRouter, Depends, Header, HTTPException, Path
from sqlalchemy.orm import Session
from app.core.permissions import require_staff
from app.core.security import AuthContext, require_csrf
from app.db.session import get_db_session
from app.schemas.disc import DiscDraftInput, DiscSubmissionInput
from app.schemas.iq import IqAnswersInput, IqStartInput
from app.services import application_context, assessment_invites, disc_questionnaire, documents, iq_test

router = APIRouter(tags=["Assessment invites"])
Token = Annotated[str, Header(alias="X-Assessment-Invite", pattern=r"^[A-Za-z0-9_-]{43}$")]
Key = Annotated[str, Header(min_length=8, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")]


def call(operation, *args):
    try:
        return operation(*args)
    except (documents.DocumentError, application_context.ContextError) as error:
        raise HTTPException(error.status, error.detail) from None


def staff_mutation(auth: AuthContext = Depends(require_csrf)):
    return require_staff(auth)


def invited_application(x_assessment_invite: Token, db: Session = Depends(get_db_session)):
    return call(assessment_invites.resolve, db, x_assessment_invite)


@router.post("/staff/applications/{application_id}/assessment-invite")
def issue(application_id: Annotated[int, Path(gt=0)], auth: AuthContext = Depends(staff_mutation),
          db: Session = Depends(get_db_session)):
    return call(assessment_invites.issue, db, application_id, auth.user.id)


@router.get("/assessment-invite")
def details(application=Depends(invited_application), db: Session = Depends(get_db_session)):
    return call(assessment_invites.describe, db, application)


@router.get("/assessment-invite/disc-questionnaire")
def disc(application=Depends(invited_application), db: Session = Depends(get_db_session)):
    return call(disc_questionnaire.view, db, application.id, None)


@router.put("/assessment-invite/disc-questionnaire/draft")
def disc_draft(payload: DiscDraftInput, application=Depends(invited_application), db: Session = Depends(get_db_session)):
    return call(disc_questionnaire.save_draft, db, application.id, None, payload)


@router.post("/assessment-invite/disc-questionnaire/submissions")
def disc_submit(payload: DiscSubmissionInput, idempotency_key: Key, application=Depends(invited_application),
                db: Session = Depends(get_db_session)):
    return call(disc_questionnaire.submit, db, application.id, None, payload, idempotency_key)


@router.get("/assessment-invite/iq-test")
def iq(application=Depends(invited_application), db: Session = Depends(get_db_session)):
    return call(iq_test.view, db, application.id, None)


@router.post("/assessment-invite/iq-test/attempt")
def iq_start(payload: IqStartInput, application=Depends(invited_application), db: Session = Depends(get_db_session)):
    return call(iq_test.start, db, application.id, None, payload)


@router.put("/assessment-invite/iq-test/attempt/answers")
def iq_draft(payload: IqAnswersInput, application=Depends(invited_application), db: Session = Depends(get_db_session)):
    return call(iq_test.save_draft, db, application.id, None, payload)


@router.post("/assessment-invite/iq-test/submissions")
def iq_submit(payload: IqAnswersInput, idempotency_key: Key, application=Depends(invited_application),
              db: Session = Depends(get_db_session)):
    return call(iq_test.submit, db, application.id, None, payload, idempotency_key)
