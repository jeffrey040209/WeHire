"""Candidate photos for staff views: found by local face detection once per resume version, then cached."""
import base64
import logging
import json
import os
from pathlib import Path
import subprocess
import sys

from sqlalchemy import select

from app.core.config import get_settings
from app.crud import documents as store
from app.models import DocumentPhoto

VERSION = "yunet-2"   # bump to re-extract every resume after changing the detector or its thresholds
DETECTOR_UNAVAILABLE = 3   # extractor exit code: the face detector could not start (not the resume's fault)
logger = logging.getLogger(__name__)


class PhotoUnavailable(Exception):
    """Extraction could not run at all (detector missing or changed); the result must not be cached."""


def extract(data, kind, settings):
    """Run the isolated extractor (app.services.resume_photo). A failure caused by the resume means "no photo";
    raises PhotoUnavailable when the detector itself cannot start, so a broken install is never cached as no photo."""
    limits = {"kind": kind, "max_bytes": settings.resume_max_bytes,
              "max_uncompressed": settings.resume_docx_max_uncompressed_bytes}
    try:
        result = subprocess.run([sys.executable, "-m", "app.services.resume_photo", json.dumps(limits)],
            input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=settings.resume_validation_timeout_seconds,
            cwd=Path(__file__).resolve().parents[2], env={"PATH": os.defpath, "PYTHONDONTWRITEBYTECODE": "1", "OMP_NUM_THREADS": "1"})   # one thread keeps OpenCV inside the memory limit
        if result.returncode == DETECTOR_UNAVAILABLE:
            raise PhotoUnavailable("Face detector unavailable")
        if result.returncode != 0 or len(result.stdout) > 400_000:
            return None
        encoded = json.loads(result.stdout).get("jpeg")
        image = base64.b64decode(encoded, validate=True) if encoded else None
        return image if image and image.startswith(b"\xff\xd8\xff") else None
    except OSError as error:   # the extractor process could not start
        raise PhotoUnavailable(str(error)) from error
    except (subprocess.TimeoutExpired, ValueError, TypeError):
        return None


def for_application(db, application_id):
    """Photo bytes from the application's latest resume, or None. Extracts on first request."""
    versions = store.versions(db, application_id)
    if not versions:
        return None
    document = versions[0]
    record = db.scalar(select(DocumentPhoto).where(DocumentPhoto.document_id == document.id))
    if record is not None and record.extraction_version == VERSION:
        return record.image
    data = store.content(db, document.id)
    try:
        image = extract(data, document.file_type, get_settings()) if data else None
    except PhotoUnavailable as error:
        logger.warning("Candidate photo extraction unavailable: %s", error)
        return None   # not cached: retried once the detector works again
    if record is None:
        db.add(DocumentPhoto(document_id=document.id, image=image, extraction_version=VERSION))
    else:
        record.image, record.extraction_version = image, VERSION
    db.commit()
    return image
