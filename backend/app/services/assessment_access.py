"""Shared assessment access for portal users and token-scoped external applications."""
from app.crud import assessment_invites, documents as document_store
from app.services import application_context, application_policy, documents


def external_configuration(db, application):
    if application is None or application.candidate_user_id is not None or not application.external_name:
        return None
    vacancy, config, active = documents.context(db, application)
    if active and vacancy.is_external and application_context.pinned(db, application):
        return config
    return None


def owned(db, application_id, user_id):
    if user_id is not None:
        return documents.owned(db, application_id, user_id)
    # Only the public assessment routes pass None, after resolving the invite token.
    application = document_store.application(db, application_id)
    if not external_configuration(db, application) or not assessment_invites.by_application(db, application_id):
        raise documents.DocumentError(404, "Assessment invite is unavailable.")
    return application


def lock(db, application_id, user_id):
    application = owned(db, application_id, user_id)
    document_store.lock_application_vacancy(db, application)
    document_store.application(db, application_id, lock=True)
    return owned(db, application_id, user_id)


def can_submit(db, application, kind):
    if application.candidate_user_id is None:
        store = application_policy.REUSABLE[kind]
        return bool(external_configuration(db, application)
                    and store.submission(db, application.id, include_deleted=True) is None)
    return documents.context(db, application)[2] and application_policy.can_submit(db, application, kind)


def submission_configuration(db, application, user_id):
    if user_id is None:
        return external_configuration(db, application)
    config = documents.context(db, application)[1]
    application_context.pin(db, application, config, user_id, "candidate_confirmation")
    return config
