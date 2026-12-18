"""Keep answers final; custom scores and background reflection are stored separately."""
import json
from functools import lru_cache
from pathlib import Path
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from app.db.soft_delete import soft_delete
from app.core.datetime_display import display_datetime
from app.core.security import role_names
from app.crud import disc as store, documents as document_store, pipeline as pipeline_store
from app.services import documents, application_policy, assessment_access, audit, disc_reports, disc_fit, jobs


@lru_cache(maxsize=1)
def definition():
    return json.loads((Path(__file__).resolve().parents[1] / "data" / "disc_questionnaire.json").read_text())


def describe(db, record, application_id=None):
    """application_id names the application being viewed; a result from another role is marked as reused."""
    if record is None:
        return None
    reused = application_id is not None and record.application_id != application_id
    return {"id": record.id, "application_id": application_id or record.application_id, "questionnaire_id": record.questionnaire_id,
        "submitted_at": display_datetime(record.created_at), "answers": record.answers,
        "groups": record.questionnaire["groups"], "status": "submitted", "reused": reused,
        **disc_reports.describe(db,record)}


def refuse_if_reused(db, application):
    if previous := application_policy.reused(db, application, "disc"):
        raise documents.DocumentError(409, f"Your DISC result from {display_datetime(previous.created_at)} already counts for this application.")


def open_for_answers(db, application):
    return assessment_access.can_submit(db, application, "disc")


def describe_draft(row, can_submit):
    if row is None or not can_submit or row.questionnaire_id != definition()["questionnaire_id"]:
        return None
    return {"answers": row.answers, "saved_at": display_datetime(row.updated_at or row.created_at)}


def view(db, application_id, user_id):
    application = assessment_access.owned(db, application_id, user_id)
    can_submit = open_for_answers(db, application)
    submission = application_policy.result(db, application, "disc")
    return {"application_id": application_id, "questionnaire": definition(), "can_submit": can_submit,
        "submission": describe(db, submission, application_id),
        "draft": None if submission else describe_draft(store.draft(db, application_id), can_submit)}


def save_draft(db, application_id, user_id, payload):
    """Upsert unfinished answers; the same locks as submit keep a late save from outliving the final response."""
    application = assessment_access.lock(db, application_id, user_id)
    if store.submission(db, application_id, include_deleted=True):
        raise documents.DocumentError(409, "Your DISC response is already submitted and is final.")
    if payload.questionnaire_id != definition()["questionnaire_id"]:
        raise documents.DocumentError(409, "The questionnaire changed. Reload to continue.")
    refuse_if_reused(db, application)
    if not open_for_answers(db, application):
        raise documents.DocumentError(409, "DISC responses are closed for this application.")
    answers = [item.model_dump(exclude_none=True) for item in sorted(payload.answers, key=lambda item: item.group)]
    row = store.draft(db, application_id, include_deleted=True)
    if row is None:
        row = store.add_draft(db, application_id=application_id, questionnaire_id=payload.questionnaire_id, answers=answers)
    else:
        row.questionnaire_id, row.answers, row.deleted_at = payload.questionnaire_id, answers, None
        row.updated_at = func.now()
    db.flush()
    db.commit()
    db.refresh(row)
    return describe_draft(row, True)


def enqueue_external_analysis(db, application, submission):
    disc_reports.ensure_report(db, submission)
    staff_id = next((staff_id for staff_id in pipeline_store.assigned_active_user_ids(db, application)
                     if role_names(db, staff_id).intersection({"hr", "hiring_manager"})), None)
    if staff_id is None:
        return
    disc_reports.enqueue(db, application, submission, "submission", automatic=True, staff_requester_id=staff_id)
    disc_fit.enqueue(db, application, staff_id, "submission", automatic=True)


def submit(db, application_id, user_id, payload, key):
    application = assessment_access.lock(db, application_id, user_id)
    answers = [item.model_dump() for item in sorted(payload.answers, key=lambda item: item.group)]
    existing = store.submission(db, application_id, include_deleted=True)
    if existing:
        if existing.deleted_at is not None or existing.idempotency_key != key or existing.questionnaire_id != payload.questionnaire_id or existing.answers != answers:
            raise documents.DocumentError(409, "Your DISC response is already submitted and is final.")
        return {**view(db, application_id, user_id), "replayed": True}
    if payload.questionnaire_id != definition()["questionnaire_id"]:
        raise documents.DocumentError(409, "The questionnaire changed. Reload before submitting.")
    refuse_if_reused(db, application)
    if not open_for_answers(db, application):
        raise documents.DocumentError(409, "DISC submission is closed for this application. A submitted DISC response cannot be replaced.")
    config = assessment_access.submission_configuration(db, application, user_id)
    try:
        record = store.add(db, application_id=application_id, configuration_id=config.id, submitted_by=user_id,
            questionnaire_id=payload.questionnaire_id, idempotency_key=key,
            questionnaire=definition(), answers=answers)
        if draft := store.draft(db, application_id):
            soft_delete(db, draft)
        if user_id is None:
            enqueue_external_analysis(db, application, record)
        else:
            disc_reports.enqueue(db, application, record, "submission", automatic=True)
            disc_fit.enqueue(db, application, user_id, "submission", automatic=True)
        audit.record(db, "assessment.submitted", actor_id=user_id, vacancy_id=application.vacancy_id,
            application_id=application_id, configuration_id=config.id)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise documents.DocumentError(409, "DISC submission changed concurrently. Reload to check your saved response.") from None
    return {**view(db, application_id, user_id), "replayed": False}


def request_report(db, application_id, user_id, key):
    application = documents.owned(db,application_id,user_id)
    document_store.lock_application_vacancy(db,application)
    application = document_store.application(db,application_id,lock=True)
    documents.owned(db,application_id,user_id)
    submission = application_policy.result(db,application,"disc")
    if not submission:
        raise documents.DocumentError(409,"Complete your DISC questionnaire before generating commentary")
    if not documents.context(db,application)[2]:
        raise documents.DocumentError(409,"This application is read-only")
    # Commentary is general, so a reused result's report is generated once, on the application it came from.
    source = application if submission.application_id == application.id else document_store.application(db,submission.application_id)
    if source is None:
        raise documents.DocumentError(409,"The application this DISC result came from is no longer available")
    disc_reports.enqueue(db,source,submission,key)
    db.commit()
    return view(db,application_id,user_id)
