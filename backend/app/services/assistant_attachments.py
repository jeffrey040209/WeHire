"""Authorised attachment descriptors, never file contents or model-selected URLs."""
from app.crud import assistant_reads as store, documents as document_store, assessments as assessment_store
from app.schemas.assistant import AttachmentReference
from app.services import documents


def descriptor(application, row):
    kind, identifier = row["kind"], row["record_id"]
    base = f"/staff/applications/{application.id}"
    path = (f"{base}/resumes/{identifier}/download" if kind == "resume" else
        f"{base}/assessments/{row['submission_id']}/images/{identifier}")
    return AttachmentReference(**row, id=f"attachment:{kind}:{identifier}", application_id=application.id,
        vacancy_id=application.vacancy_id,
        label=f"{kind.upper() if kind != 'resume' else 'Resume'} · Version {row['version']} · {row['filename']}",
        url=path).model_dump()


def listing(db, user_id, args):
    application = documents.owned(db, args.application_id, user_id, staff=True)
    rows, total = store.attachment_rows(db, application.id, args.kind, args.include_history, args.limit, args.offset)
    refs = [descriptor(application, row) for row in rows]
    return {"application_id": application.id, "items": [{key: value for key, value in ref.items() if key != "url"}
        for ref in refs], "total": total, "limit": args.limit, "offset": args.offset,
        "has_more": args.offset + len(rows) < total, "next_offset": args.offset + len(rows) if args.offset + len(rows) < total else None}, refs


def visible(db, user_id, value):
    """Rebuild the full descriptor from scoped records; reject invented metadata/URLs."""
    try:
        ref = AttachmentReference.model_validate(value)
        application = documents.owned(db, ref.application_id, user_id, staff=True)
        if ref.kind == "resume":
            record = document_store.document(db, application.id, ref.record_id)
            if record is None or ref.submission_id is not None:
                return False
            row = dict(kind="resume", record_id=record.id, submission_id=None, version=record.version,
                filename=record.original_filename, media_type=record.media_type, size_bytes=record.size_bytes)
        else:
            submission = assessment_store.submission(db, ref.submission_id) if ref.submission_id else None
            if submission is None or submission.deleted_at is not None or submission.application_id != application.id or submission.kind != ref.kind:
                return False
            record = next((image for image in assessment_store.images(db, submission.id) if image.id == ref.record_id), None)
            if record is None:
                return False
            row = dict(kind=submission.kind, record_id=record.id, submission_id=submission.id, version=submission.version,
                filename=record.original_filename, media_type=record.media_type, size_bytes=record.size_bytes)
        return descriptor(application, row) == ref.model_dump()
    except (ValueError, documents.DocumentError):
        return False
