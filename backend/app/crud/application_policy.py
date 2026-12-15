"""Historical submission checks include archived rows; deletion cannot reopen an input."""
from sqlalchemy import select
from app.models import Application, Document
from app.models.assessment import AssessmentSubmission
from app.models.eligibility import EligibilitySubmission
from app.crud import disc, iq


def latest_application(db, candidate_id, vacancy_id):
    return db.scalar(select(Application).where(Application.candidate_user_id == candidate_id,
        Application.vacancy_id == vacancy_id).order_by(Application.created_at.desc(), Application.id.desc())
        .limit(1).execution_options(include_deleted=True, populate_existing=True))


def submitted(db, application_id, kind):
    if kind == "disc":
        return disc.submission(db, application_id, include_deleted=True) is not None
    if kind == "iq" and iq.submission(db, application_id, include_deleted=True) is not None:
        return True
    model = Document if kind == "resume" else EligibilitySubmission if kind == "answers" else AssessmentSubmission
    statement = select(model.id).where(model.application_id == application_id)
    if kind == "iq":
        statement = statement.where(model.kind == kind)
    return db.scalar(statement.limit(1).execution_options(include_deleted=True)) is not None
