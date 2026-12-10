"""Candidate-owned assessment images and assigned-staff result review."""
from typing import Annotated, Literal
from fastapi import APIRouter,Depends,Header,HTTPException,Path,Request,Response
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from app.core.permissions import require_candidate,require_staff,require_admin
from app.core.datetime_display import display_datetime
from app.core.security import AuthContext,require_csrf
from app.db.session import get_db_session
from app.services import assessments as service,documents,jobs
from app.services.assessment_images import MAX_BYTES,validate,ImageError
from app.schemas.assessment import Kind

router=APIRouter(tags=['External assessments'])
Id=Annotated[int,Path(gt=0)]
Key=Annotated[str,Header(min_length=8,max_length=128,pattern=r'^[A-Za-z0-9._:-]+$')]

def call(operation,*args,**kwargs):
    try:return operation(*args,**kwargs)
    except (documents.DocumentError,jobs.JobError) as error:raise HTTPException(error.status,error.detail) from None

def candidate_mutation(auth:AuthContext=Depends(require_csrf)):return require_candidate(auth)
def staff_mutation(auth:AuthContext=Depends(require_csrf)):return require_staff(auth)

@router.get('/candidate/assessment-links')
def candidate_links(auth:AuthContext=Depends(require_candidate),db:Session=Depends(get_db_session)):
    """Administrator-managed external DISC/IQ tests a candidate can choose from."""
    return service.links(db)

@router.get('/applications/{application_id}/assessments')
def candidate_list(application_id:Id,auth:AuthContext=Depends(require_candidate),db:Session=Depends(get_db_session)):
    return call(service.listing,db,application_id,auth.user.id)

@router.post('/applications/{application_id}/assessments/{kind}',status_code=201,max_body_size=MAX_BYTES*3+65536)
async def upload(application_id:Id,kind:Kind,request:Request,idempotency_key:Key,
                 auth:AuthContext=Depends(candidate_mutation),db:Session=Depends(get_db_session)):
    await run_in_threadpool(call,service.scope,db,application_id,auth.user.id)
    if request.headers.get('content-type','').split(';',1)[0]!='multipart/form-data':raise HTTPException(415,'Use multipart/form-data')
    images=[]
    async with request.form(max_files=3,max_fields=1,max_part_size=1024) as form:
        files=form.getlist('files');provider=form.get('provider')
        if set(form.keys())!={'files','provider'} or not isinstance(provider,str) or not 1<=len(files)<=3 or any(not isinstance(f,UploadFile) for f in files):raise HTTPException(422,'Provide provider and one to three image files named files')
        for file in files:
            data=await file.read(MAX_BYTES+1)
            try:images.append(await run_in_threadpool(validate,data,file.filename))
            except ImageError as error:raise HTTPException(422,str(error)) from None
    return await run_in_threadpool(call,service.upload,db,application_id,auth.user.id,kind,provider,images,idempotency_key)

@router.get('/staff/applications/{application_id}/assessments')
def staff_list(application_id:Id,auth:AuthContext=Depends(require_staff),db:Session=Depends(get_db_session)):
    return call(service.listing,db,application_id,auth.user.id,staff=True)

@router.post('/staff/applications/{application_id}/assessments/{submission_id}/interpret',status_code=202)
def retry(application_id:Id,submission_id:Id,idempotency_key:Key,auth:AuthContext=Depends(staff_mutation),db:Session=Depends(get_db_session)):
    return call(service.retry,db,application_id,submission_id,auth,idempotency_key)

@router.get('/admin/applications/{application_id}/assessments')
def admin_list(application_id:Id,auth:AuthContext=Depends(require_admin),db:Session=Depends(get_db_session)):
    data=call(service.listing,db,application_id,auth.user.id,admin=True)
    data['resumes']=[{'id':row.id,'original_filename':row.original_filename,'version':row.version,'file_type':row.file_type,
        'size_bytes':row.size_bytes,'created_at':display_datetime(row.created_at)} for row in service.document_store.versions(db,application_id)]
    return data

@router.get('/admin/applications/{application_id}/resumes/{document_id}/download')
def admin_resume(application_id:Id,document_id:Id,auth:AuthContext=Depends(require_admin),db:Session=Depends(get_db_session)):
    call(service.scope,db,application_id,auth.user.id,admin=True)
    record=service.document_store.document(db,application_id,document_id)
    if record is None:raise HTTPException(404,'Resume not found')
    data=service.document_store.content(db,record.id)
    return Response(data,media_type=record.media_type,headers={'Content-Disposition':f'attachment; filename="resume.{record.file_type}"','Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})

def image_response(db,app_id,submission_id,image_id,user_id,**kwargs):
    data,media=call(service.download,db,app_id,submission_id,image_id,user_id,**kwargs)
    return Response(data,media_type=media,headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Content-Disposition':'inline','Content-Security-Policy':"sandbox; default-src 'none'"})

@router.get('/applications/{application_id}/assessments/{submission_id}/images/{image_id}')
def candidate_image(application_id:Id,submission_id:Id,image_id:Id,auth:AuthContext=Depends(require_candidate),db:Session=Depends(get_db_session)):
    return image_response(db,application_id,submission_id,image_id,auth.user.id)

@router.get('/staff/applications/{application_id}/assessments/{submission_id}/images/{image_id}')
def staff_image(application_id:Id,submission_id:Id,image_id:Id,auth:AuthContext=Depends(require_staff),db:Session=Depends(get_db_session)):
    return image_response(db,application_id,submission_id,image_id,auth.user.id,staff=True)

@router.get('/admin/applications/{application_id}/assessments/{submission_id}/images/{image_id}')
def admin_image(application_id:Id,submission_id:Id,image_id:Id,auth:AuthContext=Depends(require_admin),db:Session=Depends(get_db_session)):
    return image_response(db,application_id,submission_id,image_id,auth.user.id,admin=True)
