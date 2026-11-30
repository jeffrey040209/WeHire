"""Authenticated candidate browsing and self-application; no staff/admin creation path."""
from typing import Annotated
from fastapi import APIRouter, Body, Depends, HTTPException, Path, Query, Response
from sqlalchemy.orm import Session
from app.core.permissions import require_candidate
from app.core.security import AuthContext, require_csrf
from app.db.session import get_db_session
from app.schemas.candidate_vacancy import CandidateVacancy, VacancyPage, SelfApplicationInput, SelfApplicationResult
from app.services import candidate_vacancies as service

router=APIRouter(prefix="/candidate/vacancies",tags=["Candidate vacancies"])
Identifier=Annotated[int,Path(gt=0)]

def mutation(auth:AuthContext=Depends(require_csrf)):
    return require_candidate(auth)

def call(operation,*args):
    try:return operation(*args)
    except service.CandidateVacancyError as error:
        raise HTTPException(error.status,error.detail) from None

@router.get("",response_model=VacancyPage)
def listing(q:str=Query(default="",max_length=100),limit:int=Query(default=12,ge=1,le=50),
            offset:int=Query(default=0,ge=0),auth:AuthContext=Depends(require_candidate),db:Session=Depends(get_db_session)):
    return call(service.listing,db,q,limit,offset)

@router.get("/{vacancy_id}",response_model=CandidateVacancy)
def detail(vacancy_id:Identifier,auth:AuthContext=Depends(require_candidate),db:Session=Depends(get_db_session)):
    return call(service.detail,db,vacancy_id)

@router.post("/{vacancy_id}/apply",response_model=SelfApplicationResult,status_code=201,
             responses={200:{"model":SelfApplicationResult}})
def apply(vacancy_id:Identifier,response:Response,payload:SelfApplicationInput=Body(default=SelfApplicationInput()),
          auth:AuthContext=Depends(mutation),db:Session=Depends(get_db_session)):
    result=call(service.apply,db,auth,vacancy_id)
    response.status_code=201 if result.created else 200
    return result
