"""Staff-only external intake with bounded multipart uploads and CSRF protection."""
from typing import Annotated
from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Request
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from app.core.config import get_settings
from app.core.permissions import require_staff
from app.core.security import AuthContext, require_csrf
from app.db.session import get_db_session
from app.schemas.external_screening import StartScreening
from app.services import external_screening as service, documents, vacancies, jobs

router = APIRouter(prefix="/staff/vacancies/{vacancy_id}/external-screening", tags=["external screening"])
Identifier = Annotated[int, Path(gt=0)]
Key = Annotated[str, Header(min_length=8, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")]


def mutation(auth: AuthContext = Depends(require_csrf)):
    return require_staff(auth)


def call(operation, *args, **kwargs):
    try: return operation(*args, **kwargs)
    except (jobs.JobError, documents.DocumentError, vacancies.VacancyError, service.application_context.ContextError) as error:
        raise HTTPException(error.status, error.detail) from None


@router.get("")
def listing(vacancy_id: Identifier, limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0),
    auth: AuthContext = Depends(require_staff), db: Session = Depends(get_db_session)):
    return call(service.listing, db, vacancy_id, auth, limit, offset)


@router.post("/uploads", status_code=201, max_body_size=get_settings().resume_max_bytes + 65536)
async def upload(vacancy_id: Identifier, request: Request, idempotency_key: Key,
    auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    await run_in_threadpool(call, service.scoped, db, vacancy_id, auth.user.id)
    if request.headers.get("content-type", "").split(";", 1)[0].lower() != "multipart/form-data":
        raise HTTPException(415, "Send a PDF or DOCX using multipart/form-data")
    async with request.form(max_files=1, max_fields=0, max_part_size=1024) as form:
        file = form.get("file")
        if set(form.keys()) != {"file"} or not isinstance(file, UploadFile):
            raise HTTPException(422, "Provide exactly one file named file")
        name = call(documents.filename, file.filename)
        data = await file.read(get_settings().resume_max_bytes + 1)
    kind = await run_in_threadpool(call, documents.validate, data, name)
    text = await run_in_threadpool(documents.extract_text, data, kind)
    return await run_in_threadpool(call, service.upload, db, vacancy_id, auth, idempotency_key, name, data, kind, text)


@router.post("/{application_id}/archive")
def remove(vacancy_id: Identifier, application_id: Identifier,
    auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    return call(service.remove, db, vacancy_id, auth, application_id)


@router.post("/start", status_code=202)
def start(vacancy_id: Identifier, payload: StartScreening,
    auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    return call(service.start, db, vacancy_id, auth, payload)
