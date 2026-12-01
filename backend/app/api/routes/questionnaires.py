"""Staff-only mandatory-rule questions; no candidate answer or screening endpoints."""
from typing import Annotated
from fastapi import APIRouter,Depends,Header,HTTPException,Path
from sqlalchemy.orm import Session
from app.core.permissions import require_staff
from app.core.security import AuthContext,require_csrf
from app.db.session import get_db_session
from app.schemas.questionnaire import GenerationRequest,PublishRequest
from app.services import jobs,questionnaires,vacancies

router=APIRouter(prefix="/staff/vacancies/{vacancy_id}/versions/{version_id}",tags=["Mandatory questions"])
Identifier=Annotated[int,Path(gt=0)]
Key=Annotated[str,Header(min_length=8,max_length=128,pattern=r"^[A-Za-z0-9._:-]+$")]

def mutation(auth:AuthContext=Depends(require_csrf)):
    return require_staff(auth)

def call(operation,*args):
    try:return operation(*args)
    except (jobs.JobError,vacancies.VacancyError) as error:
        raise HTTPException(error.status,error.detail) from None

@router.get("/questionnaires")
def overview(vacancy_id:Identifier,version_id:Identifier,auth:AuthContext=Depends(require_staff),db:Session=Depends(get_db_session)):
    return call(questionnaires.overview,db,auth,vacancy_id,version_id)

@router.post("/questionnaire-jobs",status_code=202)
def generate(vacancy_id:Identifier,version_id:Identifier,payload:GenerationRequest,idempotency_key:Key,
    auth:AuthContext=Depends(mutation),db:Session=Depends(get_db_session)):
    return call(questionnaires.enqueue,db,auth,vacancy_id,version_id,payload,idempotency_key)

@router.get("/questionnaire-jobs/{job_id}")
def status(vacancy_id:Identifier,version_id:Identifier,job_id:Identifier,auth:AuthContext=Depends(require_staff),db:Session=Depends(get_db_session)):
    return call(questionnaires.status,db,auth,vacancy_id,version_id,job_id)

@router.post("/questionnaires/{questionnaire_id}/publish")
def publish(vacancy_id:Identifier,version_id:Identifier,questionnaire_id:Identifier,payload:PublishRequest,
    auth:AuthContext=Depends(mutation),db:Session=Depends(get_db_session)):
    return call(questionnaires.publish,db,auth,vacancy_id,version_id,questionnaire_id,payload)
