"""Internal evidence APIs. Candidates never receive extracted fact records."""
from typing import Annotated
from fastapi import APIRouter, Depends, Header, HTTPException, Path
from sqlalchemy.orm import Session
from app.core.permissions import require_staff
from app.core.security import AuthContext, require_csrf
from app.db.session import get_db_session
from app.services import documents, evidence, jobs

router=APIRouter(prefix="/staff/applications/{application_id}/resumes/{document_id}",tags=["Resume evidence"])
Identifier=Annotated[int,Path(gt=0)]
Key=Annotated[str,Header(min_length=8,max_length=128,pattern=r"^[A-Za-z0-9._:-]+$")]

def mutation(auth:AuthContext=Depends(require_csrf)):
    return require_staff(auth)

def call(operation,*args):
    try:return operation(*args)
    except (documents.DocumentError,jobs.JobError) as error:
        raise HTTPException(error.status,error.detail) from None

@router.post("/extraction-jobs",status_code=202)
def enqueue(application_id:Identifier,document_id:Identifier,idempotency_key:Key,
            auth:AuthContext=Depends(mutation),db:Session=Depends(get_db_session)):
    return call(evidence.enqueue,db,auth,application_id,document_id,idempotency_key)

@router.get("/extraction-jobs")
def history(application_id:Identifier,document_id:Identifier,
            auth:AuthContext=Depends(require_staff),db:Session=Depends(get_db_session)):
    return call(evidence.list_jobs,db,auth,application_id,document_id)

@router.get("/extraction-jobs/{job_id}")
def status(application_id:Identifier,document_id:Identifier,job_id:Identifier,
           auth:AuthContext=Depends(require_staff),db:Session=Depends(get_db_session)):
    return call(evidence.status,db,auth,application_id,document_id,job_id)

@router.get("/evidence")
def records(application_id:Identifier,document_id:Identifier,
            auth:AuthContext=Depends(require_staff),db:Session=Depends(get_db_session)):
    return call(evidence.evidence,db,auth,application_id,document_id)
