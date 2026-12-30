"""Job offers: prepare, preview, attach files, send from Gmail or mark as sent, and record the candidate's answer."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from app.core.permissions import require_staff
from app.core.security import AuthContext, require_csrf
from app.db.session import get_db_session
from app.schemas.offer import OfferInput, OfferResponse
from app.services import offers

router = APIRouter(tags=["Offers"])

Identifier = Annotated[int, Path(gt=0)]


def mutation(auth: AuthContext = Depends(require_csrf)):
    return require_staff(auth)


def call(fn, *args):
    try:
        return fn(*args)
    except offers.Error as error:
        raise HTTPException(error.status, error.detail) from None


@router.get("/staff/applications/{application_id}/offer")
def overview(application_id: Identifier, auth: AuthContext = Depends(require_staff), db: Session = Depends(get_db_session)):
    return call(offers.overview, db, auth, application_id)


@router.put("/staff/applications/{application_id}/offer")
def save(application_id: Identifier, payload: OfferInput, auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    return call(offers.save, db, auth, application_id, payload)


@router.post("/staff/applications/{application_id}/offer/preview")
def preview(application_id: Identifier, payload: OfferInput, auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    return call(offers.preview, db, auth, application_id, payload)


@router.get("/staff/offers/{offer_id}/email")
def email(offer_id: Identifier, auth: AuthContext = Depends(require_staff), db: Session = Depends(get_db_session)):
    return call(offers.email, db, auth, offer_id)


@router.post("/staff/offers/{offer_id}/attachments", openapi_extra={"requestBody": {"required": True, "content": {"multipart/form-data": {
    "schema": {"type": "object", "required": ["file"], "properties": {"file": {"type": "string", "format": "binary"}}}}}}})
async def add_attachment(offer_id: Identifier, request: Request, auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "multipart/form-data":
        raise HTTPException(415, "Send one file using multipart/form-data")
    async with request.form(max_files=1, max_fields=0, max_part_size=1024) as form:
        file = form.get("file")
        if set(form.keys()) != {"file"} or not isinstance(file, UploadFile):
            raise HTTPException(422, "Provide exactly one file named file")
        name, data = file.filename, await file.read(offers.MAX_FILE_BYTES + 1)
    return await run_in_threadpool(call, offers.add_attachment, db, auth, offer_id, name, data)


@router.delete("/staff/offers/{offer_id}/attachments/{attachment_id}")
def remove_attachment(offer_id: Identifier, attachment_id: Identifier, auth: AuthContext = Depends(mutation),
                      db: Session = Depends(get_db_session)):
    return call(offers.remove_attachment, db, auth, offer_id, attachment_id)


@router.get("/staff/offers/{offer_id}/attachments/{attachment_id}")
def download_attachment(offer_id: Identifier, attachment_id: Identifier, auth: AuthContext = Depends(require_staff),
                        db: Session = Depends(get_db_session)):
    data, media, headers = call(offers.download_attachment, db, auth, offer_id, attachment_id)
    return Response(data, media_type=media, headers=headers)


@router.post("/staff/offers/{offer_id}/send")
def send(offer_id: Identifier, auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    return call(offers.send, db, auth, offer_id)


@router.post("/staff/offers/{offer_id}/sent")
def mark_sent(offer_id: Identifier, auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    return call(offers.mark_sent, db, auth, offer_id)


@router.post("/staff/offers/{offer_id}/response")
def respond(offer_id: Identifier, payload: OfferResponse, auth: AuthContext = Depends(mutation), db: Session = Depends(get_db_session)):
    return call(offers.respond, db, auth, offer_id, payload)
