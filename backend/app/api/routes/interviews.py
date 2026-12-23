"""Interview scheduling for shortlisted applications and each staff member's Google connection."""
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.core.permissions import require_staff
from app.core.security import AuthContext, get_current_auth, require_csrf
from app.db.session import get_db_session
from app.schemas.interview import CancelInput, DocumentsInput, EmailKind, InterviewInput, InterviewPreview
from app.schemas.interview_prep import PrepEdit
from app.services import interview_prep, interviews

router = APIRouter(tags=["Interviews"])

Identifier = Annotated[int, Path(gt=0)]


def mutation(auth: AuthContext = Depends(require_csrf)):
    return require_staff(auth)


def call(fn, *args):
    try:
        return fn(*args)
    except interviews.InterviewError as error:
        raise HTTPException(error.status, error.detail) from None


@router.get("/staff/interviews")
def listing(auth: AuthContext = Depends(require_staff), db: Session = Depends(get_db_session)):
    return call(interviews.listing, db, auth)


@router.get("/staff/applications/{application_id}/interviews")
def for_application(application_id: Identifier, auth: AuthContext = Depends(require_staff), db: Session = Depends(get_db_session)):
    return call(interviews.overview, db, auth, application_id)


@router.post("/staff/applications/{application_id}/interviews", status_code=201)
def schedule(application_id: Identifier, payload: InterviewInput, auth: AuthContext = Depends(mutation),
             db: Session = Depends(get_db_session)):
    return call(interviews.schedule, db, auth, application_id, payload)


@router.post("/staff/applications/{application_id}/interviews/preview")
def preview(application_id: Identifier, payload: InterviewPreview, auth: AuthContext = Depends(mutation),
            db: Session = Depends(get_db_session)):
    """The invitation email for a form still being filled in; nothing is saved."""
    return call(interviews.preview, db, auth, application_id, payload)


@router.put("/staff/interviews/{interview_id}")
def update(interview_id: Identifier, payload: InterviewInput, auth: AuthContext = Depends(mutation),
           db: Session = Depends(get_db_session)):
    """Edit or reschedule; a new time or place after the invite was sent leaves an update email to send."""
    return call(interviews.update, db, auth, interview_id, payload)


@router.get("/staff/interviews/{interview_id}/email")
def email(interview_id: Identifier, kind: Annotated[str | None, Query(pattern="^(invite|reschedule|cancel)$")] = None,
          auth: AuthContext = Depends(require_staff), db: Session = Depends(get_db_session)):
    return call(interviews.email, db, auth, interview_id, kind)


@router.post("/staff/interviews/{interview_id}/gmail-draft")
def gmail_draft(interview_id: Identifier, payload: EmailKind, auth: AuthContext = Depends(mutation),
                db: Session = Depends(get_db_session)):
    return call(interviews.gmail_draft, db, auth, interview_id, payload.kind)


@router.post("/staff/interviews/{interview_id}/send")
def send(interview_id: Identifier, payload: EmailKind, auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    """Send the pending email from the user's connected Gmail and mark it sent."""
    return call(interviews.send_email, db, auth, interview_id, payload.kind)


@router.post("/staff/interviews/{interview_id}/sent")
def mark_sent(interview_id: Identifier, auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    return call(interviews.mark_sent, db, auth, interview_id)


@router.post("/staff/interviews/{interview_id}/documents")
def documents(interview_id: Identifier, payload: DocumentsInput, auth: AuthContext = Depends(mutation),
              db: Session = Depends(get_db_session)):
    return call(interviews.set_documents, db, auth, interview_id, payload.received)


@router.post("/staff/interviews/{interview_id}/cancel")
def cancel(interview_id: Identifier, payload: CancelInput, auth: AuthContext = Depends(mutation),
           db: Session = Depends(get_db_session)):
    return call(interviews.cancel, db, auth, interview_id, payload.notify)


@router.get("/staff/interviews/{interview_id}/prep")
def prep(interview_id: Identifier, auth: AuthContext = Depends(require_staff), db: Session = Depends(get_db_session)):
    """The interview prep sheet: score, gaps with follow-up questions, things to confirm and the role's questions."""
    return call(interview_prep.view, db, auth, interview_id)


@router.post("/staff/interviews/{interview_id}/prep/questions", status_code=202)
def prep_generate(interview_id: Identifier, auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session),
                  idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key", min_length=8, max_length=128)] = None):
    """Queue one AI call that writes follow-up questions for the weak criteria; the sheet shows them when done."""
    return call(interview_prep.enqueue, db, auth, interview_id, idempotency_key)


@router.put("/staff/interviews/{interview_id}/prep/questions")
def prep_save(interview_id: Identifier, payload: PrepEdit, auth: AuthContext = Depends(mutation),
              db: Session = Depends(get_db_session)):
    """Save the follow-up questions as staff edited them."""
    return call(interview_prep.save, db, auth, interview_id, payload)


@router.get("/staff/google")
def google_status(auth: AuthContext = Depends(require_staff), db: Session = Depends(get_db_session)):
    return interviews.google_status(db, auth)


@router.post("/staff/google/connect")
def google_connect(return_to: Annotated[str, Query(max_length=300)] = "/staff/interviews",
                   auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    """The Google consent page to open; Google sends the browser back to /staff/google/callback."""
    return call(interviews.connect_url, db, auth, return_to)


@router.get("/staff/google/callback", include_in_schema=False)
def google_callback(request: Request, code: Annotated[str | None, Query(max_length=2000)] = None,
                    state: Annotated[str | None, Query(max_length=2000)] = None,
                    error: Annotated[str | None, Query(max_length=200)] = None, db: Session = Depends(get_db_session)):
    # A top-level redirect from Google: answer with a page to go to, never JSON.
    try:
        auth = require_staff(get_current_auth(request, db))
    except HTTPException:
        return RedirectResponse("/sign-in", status_code=303)
    return RedirectResponse(interviews.finish_connect(db, auth, code, state, error), status_code=303,
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


@router.post("/staff/google/disconnect")
def google_disconnect(auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    return interviews.disconnect(db, auth)
