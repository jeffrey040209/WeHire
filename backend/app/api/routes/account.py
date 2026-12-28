"""Settings for the signed-in person: profile photo, password, signed-in devices, and (candidates) data and closing."""
import json
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile

from app.core.config import get_settings
from app.core.permissions import require_candidate
from app.core.security import COOKIE_NAME, AuthContext, get_current_auth, require_csrf
from app.db.session import get_db_session
from app.services import account

router = APIRouter(prefix="/auth", tags=["Account settings"])
PHOTO_BODY = account.PHOTO_MAX_BYTES + 65536


class ChangePasswordInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: SecretStr = Field(max_length=1024)
    password: SecretStr = Field(min_length=6, max_length=128)


class CloseInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: SecretStr = Field(max_length=1024)


def call(operation, *args):
    try:
        return operation(*args)
    except account.AccountError as error:
        raise HTTPException(error.status, error.detail) from None


def candidate_mutation(auth: AuthContext = Depends(require_csrf)) -> AuthContext:
    return require_candidate(auth)


@router.get("/photo")
def own_photo(auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_db_session)):
    image = account.photo(db, auth.user.id)
    if image is None:
        return Response(status_code=404)
    # The URL carries the photo version, so a cached copy is replaced as soon as the photo changes.
    return Response(content=image, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@router.put("/photo", max_body_size=PHOTO_BODY,
            openapi_extra={"requestBody": {"required": True, "content": {"multipart/form-data": {"schema": {
                "type": "object", "required": ["file"], "properties": {"file": {"type": "string", "format": "binary"}}}}}}})
async def upload_photo(request: Request, auth: AuthContext = Depends(require_csrf), db: Session = Depends(get_db_session)) -> dict:
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "multipart/form-data":
        raise HTTPException(415, "Send one image using multipart/form-data")
    async with request.form(max_files=1, max_fields=0, max_part_size=1024) as form:
        file = form.get("file")
        if set(form.keys()) != {"file"} or not isinstance(file, UploadFile):
            raise HTTPException(422, "Provide exactly one file named file")
        data = await file.read(account.PHOTO_MAX_BYTES + 1)
    await run_in_threadpool(call, account.set_photo, db, auth.user, data)
    return {"photo": account.photo_version(db, auth.user.id)}


@router.delete("/photo")
def delete_photo(auth: AuthContext = Depends(require_csrf), db: Session = Depends(get_db_session)) -> dict:
    account.remove_photo(db, auth.user)
    return {"photo": None}


@router.post("/password")
def change_password(payload: ChangePasswordInput, auth: AuthContext = Depends(require_csrf),
                    db: Session = Depends(get_db_session)) -> dict:
    ended = call(account.change_password, db, auth, payload.current_password.get_secret_value(),
                 payload.password.get_secret_value())
    return {"signed_out": ended}


@router.get("/sessions")
def sessions(auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_db_session)) -> dict:
    return account.sessions(db, auth)


@router.post("/sessions/sign-out-others")
def sign_out_others(auth: AuthContext = Depends(require_csrf), db: Session = Depends(get_db_session)) -> dict:
    return {"signed_out": account.end_other_sessions(db, auth)}


@router.delete("/sessions/{session_id}", status_code=204)
def end_session(session_id: Annotated[int, Path(gt=0)], auth: AuthContext = Depends(require_csrf),
                db: Session = Depends(get_db_session)) -> None:
    call(account.end_session, db, auth, session_id)


@router.get("/export")
def export(auth: AuthContext = Depends(require_candidate), db: Session = Depends(get_db_session)) -> Response:
    data = account.export(db, auth)
    return Response(content=json.dumps(data, indent=2, ensure_ascii=False), media_type="application/json",
                    headers={"Content-Disposition": 'attachment; filename="wehire-my-data.json"', "Cache-Control": "no-store"})


@router.post("/close", status_code=204)
def close(payload: CloseInput, response: Response, auth: AuthContext = Depends(candidate_mutation),
          db: Session = Depends(get_db_session)) -> None:
    call(account.close, db, auth, payload.password.get_secret_value())
    response.delete_cookie(COOKIE_NAME, path="/", secure=get_settings().auth_cookie_secure, httponly=True, samesite="lax")
