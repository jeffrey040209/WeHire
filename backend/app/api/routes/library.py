"""Private staff document library; no candidate or public document endpoints."""
from typing import Annotated
from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Request, Response
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from app.core.config import get_settings
from app.core.permissions import require_staff
from app.core.security import AuthContext, require_csrf
from app.db.session import get_db_session
from app.schemas.library import RetrievalRequest
from app.services import documents, library, project_retrieval, jobs
from app.services.document_processing import ProcessingError

router = APIRouter(prefix="/staff/documents", tags=["Document library"])
Identifier = Annotated[int, Path(gt=0)]
Key = Annotated[str, Header(min_length=8, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")]


def mutation(auth: AuthContext = Depends(require_csrf)):
    return require_staff(auth)


def call(operation, *args, **kwargs):
    try:
        return operation(*args, **kwargs)
    except (library.LibraryError, jobs.JobError) as error:
        raise HTTPException(error.status, error.detail) from None
    except (ProcessingError, TimeoutError):
        raise HTTPException(502, "Document model processing failed; no partial results were returned") from None


@router.get("")
def listing(limit: Annotated[int, Query(ge=1, le=100)] = 25, offset: Annotated[int, Query(ge=0)] = 0,
            auth: AuthContext = Depends(require_staff), db: Session = Depends(get_db_session)):
    return call(library.listing, db, auth.user.id, limit, offset)


async def receive(request, response, key, auth, db, document_id=None):
    user_id = auth.user.id
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "multipart/form-data":
        raise HTTPException(415, "Send multipart/form-data with one file")
    if document_id:
        await run_in_threadpool(call, library.owned, db, document_id, user_id)
    async with request.form(max_files=1, max_fields=0, max_part_size=1024) as form:
        file = form.get("file")
        if set(form.keys()) != {"file"} or not isinstance(file, UploadFile):
            raise HTTPException(422, "Provide exactly one file named file")
        # Shared filename normaliser returns the resume service's domain error.
        try:
            name = documents.filename(file.filename)
        except Exception:
            raise HTTPException(422, "Invalid filename") from None
        data = await file.read(get_settings().rag_upload_max_bytes + 1)
    kind = await run_in_threadpool(call, library.validate, data, name)
    result = await run_in_threadpool(call, library.upload, db, user_id, name, data, kind, key, document_id)
    response.status_code = 200 if result["replayed"] else 201
    return result


@router.post("", status_code=201, max_body_size=get_settings().rag_upload_max_bytes + 65536,
    openapi_extra={"requestBody": {"required": True, "content": {"multipart/form-data": {"schema": {
        "type": "object", "required": ["file"], "properties": {"file": {"type": "string", "format": "binary"}}}}}}})
async def upload(request: Request, response: Response, idempotency_key: Key,
                 auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    return await receive(request, response, idempotency_key, auth, db)


@router.post("/retrieval-preview")
def retrieval(payload: RetrievalRequest, auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    return call(project_retrieval.retrieve, db, auth.user.id, payload)


@router.get("/{document_id}")
def detail(document_id: Identifier, auth: AuthContext = Depends(require_staff), db: Session = Depends(get_db_session)):
    return call(library.detail, db, document_id, auth.user.id)


@router.post("/{document_id}/versions", status_code=201, max_body_size=get_settings().rag_upload_max_bytes + 65536)
async def replacement(document_id: Identifier, request: Request, response: Response, idempotency_key: Key,
                      auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    return await receive(request, response, idempotency_key, auth, db, document_id)


@router.get("/{document_id}/versions/{version_id}/download")
def download(document_id: Identifier, version_id: Identifier, auth: AuthContext = Depends(require_staff),
             db: Session = Depends(get_db_session)):
    data, media, headers = call(library.download, db, document_id, version_id, auth.user.id)
    return Response(data, media_type=media, headers=headers)


@router.get("/{document_id}/versions/{version_id}/preview")
def preview(document_id: Identifier, version_id: Identifier, auth: AuthContext = Depends(require_staff),
            db: Session = Depends(get_db_session)):
    return call(library.preview, db, document_id, version_id, auth.user.id)


@router.post("/{document_id}/archive")
def archive(document_id: Identifier, auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    return call(library.archive, db, document_id, auth.user.id)


@router.post("/{document_id}/reindex", status_code=202)
def reindex(document_id: Identifier, idempotency_key: Key, auth: AuthContext = Depends(mutation),
            db: Session = Depends(get_db_session)):
    return call(library.reindex, db, document_id, auth.user.id, idempotency_key)


@router.get("/{document_id}/jobs/{job_id}")
def status(document_id: Identifier, job_id: Identifier, auth: AuthContext = Depends(require_staff),
           db: Session = Depends(get_db_session)):
    call(library.owned, db, document_id, auth.user.id)
    record = library.job_store.get(db, job_id)
    if record is None or record.task_type != "library.index" or record.payload.get("document_id") != document_id:
        raise HTTPException(404, "Document job not found")
    result = call(jobs.status, db, auth, job_id)
    calls = library.store.calls_for_job(db, job_id)
    result["embedding_calls"] = [{"id": row.id, "attempt": row.attempt, "status": row.status,
        "input_tokens": row.input_tokens, "total_tokens": row.total_tokens, "error_code": row.error_code} for row in calls]
    return result
