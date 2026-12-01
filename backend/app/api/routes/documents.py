"""Authenticated multipart submissions and attachment-only downloads."""
from typing import Annotated
from fastapi import APIRouter,Depends,Header,HTTPException,Path,Query,Request,Response
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from sqlalchemy.orm import Session
from app.core.config import get_settings
from app.core.permissions import require_candidate,require_staff
from app.core.security import AuthContext,require_csrf
from app.db.session import get_db_session
from app.schemas.document import ResumeList,UploadResult,StaffApplicationList
from app.services import documents as service

router=APIRouter(tags=["resumes"])
Identifier=Annotated[int,Path(gt=0)]
Key=Annotated[str,Header(min_length=8,max_length=128,pattern=r"^[A-Za-z0-9._:-]+$")]


def mutation(auth:AuthContext=Depends(require_csrf)):
    return require_candidate(auth)


def call(operation,*args,**kwargs):
    try:return operation(*args,**kwargs)
    except service.DocumentError as error:raise HTTPException(error.status,error.detail) from None


@router.get("/candidate/resume-contexts")
def contexts(auth:AuthContext=Depends(require_candidate),db:Session=Depends(get_db_session)):
    return service.contexts(db,auth.user.id)


@router.get("/applications/{application_id}/resumes",response_model=ResumeList)
def candidate_documents(application_id:Identifier,auth:AuthContext=Depends(require_candidate),db:Session=Depends(get_db_session)):
    return call(service.list_documents,db,application_id,auth.user.id)


@router.post("/applications/{application_id}/resumes",response_model=UploadResult,status_code=201,responses={200:{"model":UploadResult}},
    max_body_size=get_settings().resume_max_bytes+65536,
    openapi_extra={"requestBody":{"required":True,"content":{"multipart/form-data":{"schema":{
        "type":"object","required":["file"],"properties":{"file":{"type":"string","format":"binary"}}}}}}})
async def upload(application_id:Identifier,request:Request,response:Response,idempotency_key:Key,
                 auth:AuthContext=Depends(mutation),db:Session=Depends(get_db_session)):
    application=await run_in_threadpool(call,service.owned,db,application_id,auth.user.id)
    # Reject unsupported media types before invoking a form parser.
    if request.headers.get("content-type","").split(";",1)[0].strip().lower()!="multipart/form-data":
        raise HTTPException(415,"Send one PDF or DOCX using multipart/form-data")
    settings=get_settings()
    async with request.form(max_files=1,max_fields=0,max_part_size=1024) as form:
        file=form.get("file")
        if set(form.keys())!={"file"} or not isinstance(file,UploadFile):raise HTTPException(422,"Provide exactly one file named file")
        name=call(service.filename,file.filename)
        data=await file.read(settings.resume_max_bytes+1)
    # CPU/memory-bounded child process; never execute document content.
    kind=await run_in_threadpool(call,service.validate,data,name)
    text=await run_in_threadpool(service.extract_text,data,kind)
    result=await run_in_threadpool(call,service.upload,db,application.id,auth.user.id,name,data,kind,idempotency_key,text=text)
    response.status_code=201 if result["created"] else 200
    return UploadResult(**result)


@router.get("/applications/{application_id}/resumes/{document_id}/download")
def candidate_download(application_id:Identifier,document_id:Identifier,
    auth:AuthContext=Depends(require_candidate),db:Session=Depends(get_db_session)):
    data,media,headers=call(service.download,db,application_id,document_id,auth.user.id)
    return Response(data,media_type=media,headers=headers)


@router.get("/staff/applications/{application_id}/resumes",response_model=ResumeList)
def staff_documents(application_id:Identifier,auth:AuthContext=Depends(require_staff),db:Session=Depends(get_db_session)):
    return call(service.list_documents,db,application_id,auth.user.id,staff=True)


@router.get("/staff/applications/{application_id}/resumes/{document_id}/download")
def staff_download(application_id:Identifier,document_id:Identifier,
    auth:AuthContext=Depends(require_staff),db:Session=Depends(get_db_session)):
    data,media,headers=call(service.download,db,application_id,document_id,auth.user.id,staff=True)
    return Response(data,media_type=media,headers=headers)


@router.get("/applications/{application_id}/resumes/{document_id}/text")
def candidate_text(application_id:Identifier,document_id:Identifier,
    auth:AuthContext=Depends(require_candidate),db:Session=Depends(get_db_session)):
    return call(service.text_view,db,application_id,document_id,auth.user.id)


@router.get("/staff/applications/{application_id}/resumes/{document_id}/text")
def staff_text(application_id:Identifier,document_id:Identifier,
    auth:AuthContext=Depends(require_staff),db:Session=Depends(get_db_session)):
    return call(service.text_view,db,application_id,document_id,auth.user.id,staff=True)


@router.get("/staff/vacancies/{vacancy_id}/applications",response_model=StaffApplicationList)
def staff_applications(vacancy_id:Identifier,limit:Annotated[int,Query(ge=1,le=100)]=20,
    offset:Annotated[int,Query(ge=0)]=0,auth:AuthContext=Depends(require_staff),db:Session=Depends(get_db_session)):
    return call(service.staff_applications,db,vacancy_id,auth.user.id,limit,offset)
