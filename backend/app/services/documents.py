from sqlalchemy.exc import IntegrityError
from app.crud import documents as _persistence
from app.services import recruitment_pipeline
"""Scoped submission/version lifecycle; binaries never pass through metadata views."""
import json,os,re,subprocess,sys
from pathlib import Path
from urllib.parse import quote
from app.core.config import get_settings
from app.core.datetime_display import display_datetime
from app.crud import documents as store,eligibility as eligibility_store
from app.schemas.document import DocumentView
from app.services import audit, evidence, application_context, application_completion, application_policy
from app.services.document_processing import preview

MEDIA={"pdf":"application/pdf","docx":"application/vnd.openxmlformats-officedocument.wordprocessingml.document"}
ERRORS={"encrypted_file":"Password-protected PDFs are not accepted. Upload an unencrypted copy.",
    "active_content":"This document contains unsupported active content or attachments. Export a plain PDF or DOCX.",
    "archive_limit":"The DOCX archive exceeds the supported expansion limits.","unsafe_archive":"The DOCX archive is unsafe or malformed.",
    "page_limit":"The PDF exceeds the supported page limit.","complex_file":"This PDF is too complex. Export a simpler copy."}


class DocumentError(Exception):
    def __init__(self,status,detail):self.status,self.detail=status,detail


def owned(db,app_id,user_id,*,staff=False):
    result=_persistence.scoped_application(db,app_id,user_id,staff=staff)
    if result is None:raise DocumentError(404,"Application not found")
    return result


def context(db,application):
    vacancy=_persistence.vacancy_for_application(db, application)
    try:config=application_context.pinned(db,application)
    except application_context.ContextError:return vacancy,None,False
    if config is None:
        originals=store.versions(db,application.id)
        config=(_persistence.original_configuration(db, originals) if originals else store.approved_configuration(db,application.vacancy_id))
    return vacancy,config,bool(vacancy and vacancy.status=="approved" and config and config.status=="approved" and config.deleted_at is None and config.vacancy_id==application.vacancy_id)


def view(record):
    return DocumentView(**{key:getattr(record,key) for key in DocumentView.model_fields if key!="created_at"},
        created_at=display_datetime(record.created_at)).model_dump()


def contexts(db,user_id):
    from app.services import eligibility  # eligibility imports this module
    items=[]
    for application in store.candidate_applications(db,user_id):
        vacancy,config,enabled=context(db,application)
        has_resume = bool(store.versions(db, application.id))
        if enabled or has_resume or eligibility_store.binding(db,application.id):
            received = application_completion.status(db, application.id)["received"]
            questions = eligibility.mandatory_question_status(db, application)
            items.append({"application_id":application.id,"role_title":config.title if config else vacancy.title,"can_submit":enabled and application_policy.can_submit(db,application,"resume"),
                "applied_at":display_datetime(application.created_at),"has_resume":has_resume,
                "reapply_available_at":display_datetime(application_policy.reapply_at(application.created_at)),
                "can_submit_assessments":{kind:enabled and application_policy.can_submit(db,application,kind) for kind in ("disc","iq")},
                # Receipt only, for the candidate's checklist; interpretation status stays on the application page.
                "progress":{"resume":received["resume"],"questions":questions,"disc":received.get("disc",False),"iq":received.get("iq",False),
                    "complete":all(received.values()) and questions in {"submitted","not_required"}}})
    return {"items":items,"max_bytes":get_settings().resume_max_bytes}


def list_documents(db,app_id,user_id,*,staff=False):
    application=owned(db,app_id,user_id,staff=staff)
    return {"items":[view(r) for r in store.versions(db,app_id)],"max_bytes":get_settings().resume_max_bytes,
        "can_submit":context(db,application)[2] and not staff and application_policy.can_submit(db,application,"resume"),"completion":application_completion.status(db,app_id)}


def filename(value):
    value=(value or "").replace("\\","/").rsplit("/",1)[-1]
    value=re.sub(r"[\x00-\x1f\x7f]","",value).strip()
    if not value or len(value)>255 or Path(value).suffix.lower() not in {".pdf",".docx"}:
        raise DocumentError(415,"Select a PDF or DOCX resume with a valid filename (maximum 255 characters)")
    return value


def validate(data,name):
    settings=get_settings()
    if not data or len(data)>settings.resume_max_bytes:raise DocumentError(413,"Resume is empty or exceeds the file-size limit")
    limits={"max_bytes":settings.resume_max_bytes,"max_pages":settings.resume_max_pages,
        "max_uncompressed":settings.resume_docx_max_uncompressed_bytes}
    try:
        result=subprocess.run([sys.executable,"-m","app.services.resume_validation",json.dumps(limits)],
            input=data,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=settings.resume_validation_timeout_seconds,
            cwd=Path(__file__).resolve().parents[2],env={"PATH":os.defpath,"PYTHONDONTWRITEBYTECODE":"1"})
        parsed=json.loads(result.stdout) if result.returncode==0 and len(result.stdout)<1000 else {}
    except (subprocess.TimeoutExpired,ValueError,OSError):parsed={}
    if not isinstance(parsed,dict):parsed={}
    kind=parsed.get("file_type")
    if kind not in MEDIA:raise DocumentError(422,ERRORS.get(parsed.get("error"),"Resume is malformed or exceeds safe processing limits. Export a plain PDF or DOCX."))
    if Path(name).suffix.lower()!="."+kind:raise DocumentError(415,"Filename extension does not match the document contents")
    return kind


def extract_text(data,kind):
    return preview(data,kind,get_settings())


def text_view(db,app_id,doc_id,user_id,*,staff=False):
    owned(db,app_id,user_id,staff=staff)
    record=store.document(db,app_id,doc_id)
    if record is None:raise DocumentError(404,"Resume not found")
    processed=evidence.latest_text(db,record.id)
    if processed is not None:return processed
    return {"document_id":record.id,"extracted_text":store.text(db,record.id),"text_status":record.text_status,
        "text_truncated":record.text_truncated,"extraction_version":record.extraction_version}


def upload(db,app_id,user_id,name,data,kind,key,*,text=None):
    # Consistent order: stable vacancy first (approval/archive), then application.
    application=owned(db,app_id,user_id)
    _persistence.lock_application_vacancy(db, application)
    application=store.application(db,app_id,lock=True)
    owned(db,app_id,user_id)  # Recheck ownership/deletion after waiting for locks.
    existing=store.receipt(db,app_id,key)
    if existing:
        record=store.document(db,app_id,existing.document_id)
        if existing.deleted_at is not None or record is None or existing.submitted_filename!=name or record.file_type!=kind or store.content(db,record.id)!=data:
            raise DocumentError(409,"Upload key is reserved for a different or archived submission")
        audit.record(db,"resume.upload_replayed",actor_id=user_id,vacancy_id=application.vacancy_id,application_id=app_id,configuration_id=record.configuration_id)
        db.commit();return {"document":view(record),"created":False,"replayed":True,"duplicate":False,"completion":application_completion.status(db,app_id)}
    if not application_policy.can_submit(db,application,"resume"):
        raise DocumentError(409,"Your submitted resume is final. You may apply again to this vacancy after six months.")
    vacancy,config,enabled=context(db,application)
    if not enabled:raise DocumentError(409,"Resume submission requires an active approved vacancy")
    try:application_context.pin(db,application,config,user_id,"first_resume")
    except application_context.ContextError as error:raise DocumentError(error.status,error.detail) from None
    versions=store.versions(db,app_id)
    duplicate=bool(versions and versions[0].size_bytes==len(data) and versions[0].configuration_id==config.id and store.content(db,versions[0].id)==data)
    text=text or {"text":None,"status":"extraction_failed","truncated":False}
    record=versions[0] if duplicate else store.add(db,app_id,config.id,user_id,name,kind,MEDIA[kind],data,text)
    store.add_receipt(db,app_id,record.id,user_id,key,name)
    action="resume.duplicate_received" if duplicate else "resume.replaced" if versions else "resume.submitted"
    audit.record(db,action,actor_id=user_id,vacancy_id=application.vacancy_id,application_id=app_id,configuration_id=config.id)
    if not duplicate:recruitment_pipeline.on_upload(db,application,record)
    try:db.commit()
    except IntegrityError:
        db.rollback();raise DocumentError(409,"Submission changed concurrently; retry with the same upload key") from None
    return {"document":view(record),"created":not duplicate,"replayed":False,"duplicate":duplicate,"completion":application_completion.status(db,app_id)}


def download(db,app_id,doc_id,user_id,*,staff=False):
    owned(db,app_id,user_id,staff=staff)
    record=store.document(db,app_id,doc_id)
    if record is None:raise DocumentError(404,"Resume not found")
    data=store.content(db,record.id)
    if data is None:raise DocumentError(404,"Resume not found")
    return data,record.media_type,{"Content-Disposition":f"attachment; filename=\"resume.{record.file_type}\"; filename*=UTF-8''{quote(record.original_filename,safe='')}",
        "Cache-Control":"no-store","X-Content-Type-Options":"nosniff","Content-Security-Policy":"sandbox; default-src 'none'"}


def staff_applications(db,vacancy_id,user_id,limit,offset):
    vacancy=_persistence.assigned_vacancy(db, vacancy_id, user_id)
    if vacancy is None:raise DocumentError(404,"Vacancy not found")
    rows,total=store.staff_applications(db,vacancy_id,limit,offset)
    return {"vacancy":{"id":vacancy.id,"title":vacancy.title,"status":vacancy.status},
        "items":[{"application_id":row.id,"candidate_email":row.email,"is_external":row.candidate_user_id is None,
            # Name first for display: the account's name, or the name read from an external resume.
            "candidate_name":(" ".join(p for p in (row.first_name,row.last_name) if p) or None) if row.candidate_user_id else row.external_name,
            "candidate_phone":row.phone,"created_at":display_datetime(row.created_at)} for row in rows],
        "total":total,"limit":limit,"offset":offset}
