"""Scoped salary research and explicit staff review; no candidate endpoints."""
from typing import Annotated
from fastapi import APIRouter, Depends, Header, Path, HTTPException
from sqlalchemy.orm import Session
from app.core.permissions import require_staff
from app.core.security import AuthContext, require_csrf
from app.db.session import get_db_session
from app.schemas.salary import ResearchRequest, ResearchReview
from app.services import salary, jobs, vacancies

router=APIRouter(prefix="/staff/vacancies/{vacancy_id}/versions/{version_id}/salary-research",tags=["Salary research"])
Identifier=Annotated[int,Path(gt=0)]
Key=Annotated[str,Header(min_length=8,max_length=128,pattern=r"^[A-Za-z0-9._:-]+$")]

def mutation(auth:AuthContext=Depends(require_csrf)): return require_staff(auth)
def call(operation,*args):
    try:return operation(*args)
    except (jobs.JobError,vacancies.VacancyError) as error:
        raise HTTPException(error.status,error.detail) from None

@router.post("/jobs",status_code=202)
def generate(vacancy_id:Identifier,version_id:Identifier,payload:ResearchRequest,idempotency_key:Key,
             auth:AuthContext=Depends(mutation),db:Session=Depends(get_db_session)):
    return call(salary.enqueue,db,auth,vacancy_id,version_id,payload,idempotency_key)

@router.get("/jobs")
def history(vacancy_id:Identifier,version_id:Identifier,auth:AuthContext=Depends(require_staff),db:Session=Depends(get_db_session)):
    _,config=call(salary.source,db,auth.user.id,vacancy_id,version_id)
    return {"items":[salary.view(db,auth,job,config) for job in salary.store.recent(db,vacancy_id,version_id)],
            "configured":bool(salary.get_settings().tavily_api_key and salary.get_settings().tavily_api_key.get_secret_value())}

@router.get("/jobs/{job_id}")
def status(vacancy_id:Identifier,version_id:Identifier,job_id:Identifier,auth:AuthContext=Depends(require_staff),db:Session=Depends(get_db_session)):
    _,config,job=call(salary.record,db,auth,vacancy_id,version_id,job_id)
    return salary.view(db,auth,job,config)

@router.post("/jobs/{job_id}/review")
def review(vacancy_id:Identifier,version_id:Identifier,job_id:Identifier,payload:ResearchReview,
           auth:AuthContext=Depends(mutation),db:Session=Depends(get_db_session)):
    return call(salary.review,db,auth,vacancy_id,version_id,job_id,payload)
