"""Owned built-in IQ test; mutations retain candidate authorization and CSRF."""
from typing import Annotated
from fastapi import APIRouter, Depends, Header, HTTPException, Path, Response
from sqlalchemy.orm import Session
from app.core.permissions import require_candidate
from app.core.security import AuthContext, require_csrf
from app.db.session import get_db_session
from app.schemas.iq import IqAnswersInput, IqStartInput
from app.services import iq_test as service, documents, application_context

router = APIRouter(tags=["Built-in IQ test"])
Id = Annotated[int, Path(gt=0)]
Key = Annotated[str, Header(min_length=8, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")]


def mutation(auth: AuthContext = Depends(require_csrf)):
    return require_candidate(auth)


def call(operation, *args):
    try:
        return operation(*args)
    except (documents.DocumentError, application_context.ContextError) as error:
        raise HTTPException(error.status, error.detail) from None


@router.get("/applications/{application_id}/iq-test")
def test(application_id: Id, auth: AuthContext = Depends(require_candidate), db: Session = Depends(get_db_session)):
    return call(service.view, db, application_id, auth.user.id)


@router.post("/applications/{application_id}/iq-test/attempt")
def start(application_id: Id, payload: IqStartInput, auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    return call(service.start, db, application_id, auth.user.id, payload)


@router.put("/applications/{application_id}/iq-test/attempt/answers")
def save_answers(application_id: Id, payload: IqAnswersInput, auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    return call(service.save_draft, db, application_id, auth.user.id, payload)


@router.post("/applications/{application_id}/iq-test/submissions", status_code=201)
def submit(application_id: Id, payload: IqAnswersInput, idempotency_key: Key, response: Response,
           auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    result = call(service.submit, db, application_id, auth.user.id, payload, idempotency_key)
    response.status_code = 200 if result["replayed"] else 201
    return result
