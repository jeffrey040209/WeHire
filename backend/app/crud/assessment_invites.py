from sqlalchemy import select
from app.models import ExternalAssessmentInvite


def by_application(db, application_id):
    return db.scalar(select(ExternalAssessmentInvite).where(ExternalAssessmentInvite.application_id == application_id))


def by_token(db, token):
    return db.scalar(select(ExternalAssessmentInvite).where(ExternalAssessmentInvite.token == token))


def add(db, application_id, token):
    invite = ExternalAssessmentInvite(application_id=application_id, token=token)
    db.add(invite)
    return invite
