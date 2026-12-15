"""Bounded read queries shared by assistant tools; no commits."""

from sqlalchemy import select, func, literal, null, Integer, cast, union_all, case
from app.models import ProcessingJob, Application, Document, Vacancy
from app.models.assessment import AssessmentSubmission, AssessmentImage
from app.crud.application_overview import labels, contradicted_applications, score_expression


def applications(db, vacancy_ids, recommendation, decision, limit, offset):
    """One page across the given vacancies with the same review/decision labels as the staff and
    admin tables; rubric points are the current complete matching total (or None)."""
    ids = sorted(vacancy_ids)
    contradicted = contradicted_applications(db, select(Application.id).where(Application.vacancy_id.in_(ids)))
    category, outcome = labels(contradicted)
    query = select(Application.id, Application.vacancy_id, Application.created_at, Vacancy.title.label("vacancy_title"),
        category.label("recommendation"), outcome.label("decision")).join(Vacancy, Vacancy.id == Application.vacancy_id
        ).where(Application.vacancy_id.in_(ids))
    if recommendation != "all":
        query = query.where(category == recommendation)
    if decision != "all":
        query = query.where(outcome == decision)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = [dict(row) for row in db.execute(query.add_columns(score_expression().label("calculation"))
        .order_by(Application.id.desc()).limit(limit).offset(offset)).mappings()]
    return rows, total


def vacancy_counts(db, vacancy_ids):
    """{vacancy_id: (applications, not_reviewed)} using the staff table's decision label."""
    _, outcome = labels()
    rows = db.execute(select(Application.vacancy_id, func.count(),
        func.sum(case((outcome == "not_reviewed", 1), else_=0))).where(
        Application.vacancy_id.in_(sorted(vacancy_ids))).group_by(Application.vacancy_id))
    return {vacancy_id: (count, int(pending or 0)) for vacancy_id, count, pending in rows}


def jobs(db, vacancy_id, application_id=None, limit=20):
    query = select(ProcessingJob).where(ProcessingJob.vacancy_id == vacancy_id,
        ProcessingJob.task_type != "assistant.chat")
    if application_id is not None:
        query = query.where(ProcessingJob.application_id == application_id)
    return list(db.scalars(query.order_by(ProcessingJob.id.desc()).limit(limit)))


def attachment_rows(db, application_id, kind, include_history, limit, offset):
    """Metadata only: content/BYTEA tables are never queried by assistant tools."""
    resumes = select(literal("resume").label("kind"), Document.id.label("record_id"),
        cast(null(), Integer).label("submission_id"), Document.version.label("version"),
        Document.original_filename.label("filename"), Document.media_type.label("media_type"),
        Document.size_bytes.label("size_bytes")).where(
            Document.application_id == application_id, Document.deleted_at.is_(None))
    images = select(AssessmentSubmission.kind.label("kind"), AssessmentImage.id.label("record_id"),
        AssessmentSubmission.id.label("submission_id"), AssessmentSubmission.version.label("version"),
        AssessmentImage.original_filename.label("filename"), AssessmentImage.media_type.label("media_type"),
        AssessmentImage.size_bytes.label("size_bytes")).join(
            AssessmentSubmission, AssessmentSubmission.id == AssessmentImage.submission_id).where(
            AssessmentSubmission.application_id == application_id, AssessmentSubmission.deleted_at.is_(None),
            AssessmentImage.deleted_at.is_(None))
    if not include_history:
        resumes = resumes.where(Document.id == select(func.max(Document.id)).where(
            Document.application_id == application_id, Document.deleted_at.is_(None)).scalar_subquery())
        images = images.where(AssessmentSubmission.id.in_(select(func.max(AssessmentSubmission.id)).where(
            AssessmentSubmission.application_id == application_id, AssessmentSubmission.deleted_at.is_(None)
        ).group_by(AssessmentSubmission.kind)))
    if kind != "all":
        images = images.where(AssessmentSubmission.kind == kind)
    combined = (resumes if kind == "resume" else images if kind in {"disc", "iq"}
        else union_all(resumes, images)).subquery()
    total = db.scalar(select(func.count()).select_from(combined)) or 0
    rows = db.execute(select(combined).order_by(combined.c.kind, combined.c.version.desc(),
        combined.c.record_id).limit(limit).offset(offset)).mappings()
    return [dict(row) for row in rows], total
