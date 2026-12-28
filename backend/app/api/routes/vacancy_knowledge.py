"""Knowledge Base: project files shared with everyone on a vacancy."""
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Request, Response
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from app.core.config import get_settings
from app.core.permissions import require_staff
from app.core.security import AuthContext, require_csrf
from app.db.session import get_db_session
from app.services import documents, jobs, library, vacancy_knowledge as service

router = APIRouter(prefix="/staff/knowledge", tags=["Knowledge Base"])
Identifier = Annotated[int, Path(gt=0)]
Key = Annotated[str, Header(min_length=8, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")]


def mutation(auth: AuthContext = Depends(require_csrf)):
    return require_staff(auth)


def call(operation, *args):
    try:
        return operation(*args)
    except (service.KnowledgeError, library.LibraryError, jobs.JobError) as error:
        raise HTTPException(error.status, error.detail) from None


@router.get("")
def overview(auth: AuthContext = Depends(require_staff), db: Session = Depends(get_db_session)):
    """The user's vacancies with how many Knowledge Base items each holds."""
    return call(service.overview, db, auth.user.id)


@router.get("/{vacancy_id}")
def listing(vacancy_id: Identifier, auth: AuthContext = Depends(require_staff), db: Session = Depends(get_db_session)):
    return call(service.listing, db, auth.user.id, vacancy_id)


@router.get("/{vacancy_id}/versions/{version_id}/unused")
def unused(vacancy_id: Identifier, version_id: Identifier, auth: AuthContext = Depends(require_staff),
           db: Session = Depends(get_db_session)):
    """Ready files the saved AI description and scorecard did not read, for the setup page's reminder."""
    return call(service.unused, db, auth.user.id, vacancy_id, version_id)


@router.post("/{vacancy_id}/files", status_code=201, max_body_size=get_settings().rag_upload_max_bytes + 65536,
    openapi_extra={"requestBody": {"required": True, "content": {"multipart/form-data": {"schema": {
        "type": "object", "required": ["file"], "properties": {"file": {"type": "string", "format": "binary"}}}}}}})
async def upload(vacancy_id: Identifier, request: Request, idempotency_key: Key,
                 auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    """Upload a PDF or Word file; it is read in the background and its status shows in the listing."""
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "multipart/form-data":
        raise HTTPException(415, "Send multipart/form-data with one file")
    await run_in_threadpool(call, service.listing, db, auth.user.id, vacancy_id)  # access check before reading the body
    async with request.form(max_files=1, max_fields=0, max_part_size=1024) as form:
        file = form.get("file")
        if set(form.keys()) != {"file"} or not isinstance(file, UploadFile):
            raise HTTPException(422, "Provide exactly one file named file")
        try:
            name = documents.filename(file.filename)
        except Exception:
            raise HTTPException(422, "Invalid filename") from None
        data = await file.read(get_settings().rag_upload_max_bytes + 1)
    kind = await run_in_threadpool(call, library.validate, data, name)
    return await run_in_threadpool(call, service.upload, db, auth.user.id, vacancy_id, name, data, kind, idempotency_key)


@router.delete("/{vacancy_id}/items/{item_id}")
def remove(vacancy_id: Identifier, item_id: Identifier, auth: AuthContext = Depends(mutation),
           db: Session = Depends(get_db_session)):
    return call(service.remove, db, auth.user.id, vacancy_id, item_id)


@router.post("/{vacancy_id}/items/{item_id}/retry")
def retry(vacancy_id: Identifier, item_id: Identifier, idempotency_key: Key, auth: AuthContext = Depends(mutation),
          db: Session = Depends(get_db_session)):
    return call(service.retry, db, auth.user.id, vacancy_id, item_id, idempotency_key)


@router.get("/{vacancy_id}/items/{item_id}/download")
def download(vacancy_id: Identifier, item_id: Identifier, auth: AuthContext = Depends(require_staff),
             db: Session = Depends(get_db_session)):
    data, media, headers = call(service.download, db, auth.user.id, vacancy_id, item_id)
    return Response(data, media_type=media, headers=headers)
