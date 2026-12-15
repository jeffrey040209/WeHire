"""Built-in timed IQ test. The server owns the clock, the answer key and the score.

The candidate starts the clock once; answers autosave to the running attempt. A submission
after the time limit (plus a short network grace) keeps only the answers saved in time, and an
abandoned attempt is submitted from its saved answers the next time it is read or written.
"""
import json
import math
from datetime import timedelta
from functools import lru_cache
from pathlib import Path
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from app.core.datetime_display import display_datetime
from app.core.security import aware
from app.crud import iq as store, documents as document_store, jobs as job_store
from app.db.soft_delete import soft_delete
from app.services import documents, application_policy, application_context, audit

DATA = Path(__file__).resolve().parents[1] / "data"
GRACE_SECONDS = 60
METHOD = "wehire-iq-linear-1"
SCALE = {"min": 55, "max": 145, "mean": 100, "standard_deviation": 15}


@lru_cache(maxsize=1)
def definition():
    return json.loads((DATA / "iq_questionnaire.json").read_text())


@lru_cache(maxsize=1)
def answer_key():
    """Server-only: question number -> option index. Never returned to any client."""
    data = json.loads((DATA / "iq_answer_key.json").read_text())
    if data["questionnaire_id"] != definition()["questionnaire_id"]:
        raise RuntimeError("IQ answer key does not match the questionnaire")
    key = {item["question"]: definition()["options"].index(item["answer"]) for item in data["answers"]}
    if set(key) != {item["question"] for item in definition()["questions"]}:
        raise RuntimeError("IQ answer key must cover every question")
    return key


def now(db):
    return aware(job_store.clock(db))


def percentile(iq):
    z = (iq - SCALE["mean"]) / SCALE["standard_deviation"]
    return round(50 * (1 + math.erf(z / math.sqrt(2))), 1)


def score(answers, *, timed_out, seconds):
    """Weighted points (1/2/3/4 by difficulty band, 80 in all) mapped linearly onto 55–145.

    Provisional until WeHire has enough completed tests to norm the scale: 0 points -> 55,
    40 -> 100, 80 -> 145. The method id is stored so results can be recalibrated later.
    """
    key, chosen = answer_key(), {item["question"]: item["choice"] for item in answers}
    questions = definition()["questions"]
    marks = {q["question"]: chosen.get(q["question"]) == key[q["question"]] for q in questions}
    points = sum(q["points"] for q in questions if marks[q["question"]])
    maximum = sum(q["points"] for q in questions)
    iq = round(SCALE["min"] + (SCALE["max"] - SCALE["min"]) * points / maximum)
    bands = []
    for weight in sorted({q["points"] for q in questions}):
        numbers = [q["question"] for q in questions if q["points"] == weight]
        bands.append({"first": numbers[0], "last": numbers[-1], "points_each": weight,
            "correct": sum(marks[n] for n in numbers), "questions": len(numbers)})
    return {"method": METHOD, "iq": iq, "percentile": percentile(iq), **SCALE,
        "score": points, "max_score": maximum, "correct": sum(marks.values()), "answered": len(chosen),
        "questions": len(questions), "bands": bands, "timed_out": timed_out,
        "duration_seconds": min(int(seconds), definition()["time_limit_seconds"]),
        "marks": [{"question": n, "answered": n in chosen, "correct": marks[n]} for n in sorted(marks)]}


def describe(record, *, staff=False, application_id=None):
    """application_id names the application being viewed; a result from another role is marked as reused."""
    if record is None:
        return None
    result = dict(record.result)
    marks = result.pop("marks")
    reused = application_id is not None and record.application_id != application_id
    value = {"id": record.id, "application_id": application_id or record.application_id, "questionnaire_id": record.questionnaire_id,
        "submitted_at": display_datetime(record.created_at), "status": "submitted", "result": result, "reused": reused}
    if staff:
        value["marks"] = marks
    return value


def open_for_answers(db, application):
    return documents.context(db, application)[2] and application_policy.can_submit(db, application, "iq")


def deadline(row):
    return aware(row.started_at) + timedelta(seconds=definition()["time_limit_seconds"])


def expired(db, row):
    return now(db) > deadline(row) + timedelta(seconds=GRACE_SECONDS)


def describe_attempt(db, row):
    if row is None or row.questionnaire_id != definition()["questionnaire_id"]:
        return None
    remaining = (deadline(row) - now(db)).total_seconds()
    return {"started_at": display_datetime(row.started_at), "remaining_seconds": max(0, math.floor(remaining)),
        "answers": row.answers, "saved_at": display_datetime(row.updated_at or row.created_at)}


def view(db, application_id, user_id):
    application = documents.owned(db, application_id, user_id)
    submission = application_policy.result(db, application, "iq")
    row = None if submission else store.draft(db, application_id)
    if row is not None and expired(db, row) and open_for_answers(db, application):
        expire(db, application_id, user_id)
        application = documents.owned(db, application_id, user_id)
        submission = application_policy.result(db, application, "iq")
        row = None if submission else store.draft(db, application_id)
    can_submit = open_for_answers(db, application)
    return {"application_id": application_id, "questionnaire": definition(), "can_submit": can_submit,
        "submission": describe(submission, application_id=application_id),
        "attempt": describe_attempt(db, row) if can_submit else None}


def lock(db, application_id, user_id):
    application = documents.owned(db, application_id, user_id)
    document_store.lock_application_vacancy(db, application)
    application = document_store.application(db, application_id, lock=True)
    documents.owned(db, application_id, user_id)
    return application


def finalize(db, application, row, user_id, key, answers, *, timed_out):
    """Score and store the final answers, retire the attempt; the caller commits."""
    config = documents.context(db, application)[1]
    application_context.pin(db, application, config, user_id, "candidate_confirmation")
    finished = now(db)
    record = store.add(db, application_id=application.id, configuration_id=config.id, submitted_by=user_id,
        questionnaire_id=row.questionnaire_id, idempotency_key=key, started_at=row.started_at, answers=answers,
        result=score(answers, timed_out=timed_out, seconds=(finished - aware(row.started_at)).total_seconds()))
    soft_delete(db, row)
    audit.record(db, "assessment.submitted", actor_id=user_id, vacancy_id=application.vacancy_id,
        application_id=application.id, configuration_id=config.id)
    return record


def expire(db, application_id, user_id):
    """Submit an abandoned attempt from its saved answers once the time and grace are over."""
    application = lock(db, application_id, user_id)
    row = store.draft(db, application_id)
    if store.submission(db, application_id, include_deleted=True) or row is None or not expired(db, row) \
            or not open_for_answers(db, application):
        db.rollback()
        return
    try:
        finalize(db, application, row, user_id, f"expired-{row.id}", row.answers, timed_out=True)
        db.commit()
    except IntegrityError:
        db.rollback()


def active_attempt(db, application, application_id, user_id, questionnaire_id):
    if store.submission(db, application_id, include_deleted=True):
        raise documents.DocumentError(409, "Your IQ test is already submitted and is final.")
    if questionnaire_id != definition()["questionnaire_id"]:
        raise documents.DocumentError(409, "The test changed. Reload to continue.")
    if previous := application_policy.reused(db, application, "iq"):
        raise documents.DocumentError(409, f"Your IQ result from {display_datetime(previous.created_at)} already counts for this application.")
    if not open_for_answers(db, application):
        raise documents.DocumentError(409, "The IQ test is closed for this application.")
    return store.draft(db, application_id)


def start(db, application_id, user_id, payload):
    """Start the clock once; starting again returns the running attempt unchanged."""
    application = lock(db, application_id, user_id)
    row = active_attempt(db, application, application_id, user_id, payload.questionnaire_id)
    if row is None:
        if store.draft(db, application_id, include_deleted=True):
            raise documents.DocumentError(409, "This IQ test attempt has already ended.")
        row = store.add_draft(db, application_id=application_id, questionnaire_id=payload.questionnaire_id,
            started_at=now(db), answers=[])
        db.commit()
        db.refresh(row)
    else:
        db.rollback()
    return view(db, application_id, user_id)


def answers_of(payload):
    return [item.model_dump() for item in sorted(payload.answers, key=lambda item: item.question)]


def save_draft(db, application_id, user_id, payload):
    application = lock(db, application_id, user_id)
    row = active_attempt(db, application, application_id, user_id, payload.questionnaire_id)
    if row is None:
        raise documents.DocumentError(409, "Start the IQ test before answering.")
    if expired(db, row):
        try:
            finalize(db, application, row, user_id, f"expired-{row.id}", row.answers, timed_out=True)
            db.commit()
        except IntegrityError:
            db.rollback()
        raise documents.DocumentError(409, "Time is up. Your answers saved before the limit were submitted.")
    row.answers = answers_of(payload)
    row.updated_at = func.now()
    db.flush()
    db.commit()
    db.refresh(row)
    return describe_attempt(db, row)


def submit(db, application_id, user_id, payload, key):
    application = lock(db, application_id, user_id)
    existing = store.submission(db, application_id, include_deleted=True)
    if existing:
        if existing.deleted_at is None and existing.idempotency_key == key and existing.questionnaire_id == payload.questionnaire_id:
            return {**view(db, application_id, user_id), "replayed": True}
        raise documents.DocumentError(409, "Your IQ test is already submitted and is final.")
    row = active_attempt(db, application, application_id, user_id, payload.questionnaire_id)
    if row is None:
        raise documents.DocumentError(409, "Start the IQ test before submitting.")
    late = expired(db, row)
    answers = row.answers if late else answers_of(payload)
    try:
        finalize(db, application, row, user_id, key, answers, timed_out=late or now(db) > deadline(row))
        db.commit()
    except IntegrityError:
        db.rollback()
        raise documents.DocumentError(409, "IQ submission changed concurrently. Reload to check your result.") from None
    return {**view(db, application_id, user_id), "replayed": False}
