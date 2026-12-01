"""Candidate-owned confirmations and assigned-staff eligibility review."""
from typing import Annotated
from fastapi import APIRouter,Depends,Header,HTTPException,Path
from sqlalchemy.orm import Session
from app.core.permissions import require_candidate,require_staff
from app.core.security import AuthContext,require_csrf
from app.db.session import get_db_session
from app.schemas.eligibility import SubmitAnswers,ConfirmContext
from app.services import eligibility,documents,application_context

router=APIRouter(tags=["Mandatory answers"])
Identifier=Annotated[int,Path(gt=0)]
Key=Annotated[str,Header(min_length=8,max_length=128,pattern=r"^[A-Za-z0-9._:-]+$")]

def mutation(auth:AuthContext=Depends(require_csrf)):
    return require_candidate(auth)

def call(operation,*args):
    try:return operation(*args)
    except (eligibility.EligibilityError,documents.DocumentError,application_context.ContextError) as error:
        raise HTTPException(error.status,error.detail) from None

@router.get("/applications/{application_id}/mandatory-questions")
def questions(application_id:Identifier,auth:AuthContext=Depends(require_candidate),db:Session=Depends(get_db_session)):
    return call(eligibility.candidate,db,application_id,auth.user.id)

@router.post("/applications/{application_id}/mandatory-context")
def confirm(application_id:Identifier,payload:ConfirmContext,auth:AuthContext=Depends(mutation),db:Session=Depends(get_db_session)):
    return call(eligibility.confirm,db,application_id,auth.user.id,payload)

@router.post("/applications/{application_id}/mandatory-answers")
def answers(application_id:Identifier,payload:SubmitAnswers,idempotency_key:Key,auth:AuthContext=Depends(mutation),db:Session=Depends(get_db_session)):
    return call(eligibility.submit,db,application_id,auth.user.id,payload,idempotency_key)

@router.get("/applications/{application_id}/mandatory-answers/history")
def history(application_id:Identifier,auth:AuthContext=Depends(require_candidate),db:Session=Depends(get_db_session)):
    return call(eligibility.history,db,application_id,auth.user.id)

@router.get("/staff/applications/{application_id}/eligibility")
def review(application_id:Identifier,auth:AuthContext=Depends(require_staff),db:Session=Depends(get_db_session)):
    return call(eligibility.staff,db,application_id,auth.user.id)
