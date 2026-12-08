"""Assessment persistence; callers own locks and transactions."""
from sqlalchemy import func, select

from app.models.assessment import (
    AssessmentSubmission,
    AssessmentImage,
    AssessmentImageContent,
    AssessmentExtraction,
    AssessmentInterpretation,
)
from app.models import ProcessingJob, VacancyAssignment, User


def submissions(db, app_id, kind=None):
    query = select(AssessmentSubmission).where(
        AssessmentSubmission.application_id == app_id
    )

    if kind:
        query = query.where(AssessmentSubmission.kind == kind)

    return list(db.scalars(query.order_by(AssessmentSubmission.id.desc()).limit(100)))


def submission(db, identifier):
    return db.get(AssessmentSubmission, identifier)


def receipt(db, app_id, key):
    return db.scalar(
        select(AssessmentSubmission)
        .where(
            AssessmentSubmission.application_id == app_id,
            AssessmentSubmission.idempotency_key == key,
        )
        .execution_options(include_deleted=True)
    )


def images(db, identifier):
    return list(
        db.scalars(
            select(AssessmentImage)
            .where(AssessmentImage.submission_id == identifier)
            .order_by(AssessmentImage.position)
        )
    )


def content(db, image_id):
    return db.scalar(
        select(AssessmentImageContent.file_bytes).where(
            AssessmentImageContent.image_id == image_id
        )
    )


def jobs(db, identifier):
    return list(
        db.scalars(
            select(ProcessingJob)
            .where(
                ProcessingJob.task_type == "assessment.interpret",
                ProcessingJob.payload["submission_id"].as_integer() == identifier,
            )
            .order_by(ProcessingJob.id.desc())
            .limit(30)
        )
    )


def extracted(db, job_id):
    return db.scalar(
        select(AssessmentExtraction).where(AssessmentExtraction.job_id == job_id)
    )


def explanation(db, job_id):
    return db.scalar(
        select(AssessmentInterpretation).where(AssessmentInterpretation.job_id == job_id)
    )


def assigned_users(db, vacancy_id):
    return list(
        db.scalars(
            select(User)
            .join(VacancyAssignment, VacancyAssignment.user_id == User.id)
            .where(
                VacancyAssignment.vacancy_id == vacancy_id,
                User.is_active.is_(True),
            )
            .order_by(User.id)
        )
    )


def add_submission(db, **values):
    version = (
        db.scalar(
            select(func.max(AssessmentSubmission.version))
            .where(
                AssessmentSubmission.application_id == values["application_id"],
                AssessmentSubmission.kind == values["kind"],
            )
            .execution_options(include_deleted=True)
        )
        or 0
    ) + 1

    row = AssessmentSubmission(version=version, **values)
    db.add(row)
    db.flush()

    return row


def add_image(db, submission_id, position, image):
    metadata, data = image

    row = AssessmentImage(
        submission_id=submission_id,
        position=position,
        **metadata,
    )
    db.add(row)
    db.flush()

    db.add(AssessmentImageContent(image_id=row.id, file_bytes=data))
    db.flush()

    return row


def save_result(db, job_id, submission_id, extracted_data, explanation_data):
    row = AssessmentExtraction(
        job_id=job_id,
        submission_id=submission_id,
        data=extracted_data,
    )
    db.add(row)
    db.flush()

    db.add(
        AssessmentInterpretation(
            job_id=job_id,
            extraction_id=row.id,
            data=explanation_data,
        )
    )
    db.flush()


def submitted_kinds(db, application_id):
    """All active submission kinds, without the paginated history limit."""
    return set(
        db.scalars(
            select(AssessmentSubmission.kind)
            .where(AssessmentSubmission.application_id == application_id)
            .distinct()
        )
    )


def latest_submission(db, application_id, kind):
    return db.scalar(
        select(AssessmentSubmission)
        .where(
            AssessmentSubmission.application_id == application_id,
            AssessmentSubmission.kind == kind,
        )
        .order_by(AssessmentSubmission.id.desc())
        .limit(1)
    )
