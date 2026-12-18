"""Issue one permanent bearer link scoped to a single external application's tests."""
from secrets import token_urlsafe
from app.crud import assessment_invites as store, documents as document_store
from app.services import assessment_access, application_policy, audit, documents


def issue(db, application_id, staff_id):
    application = documents.owned(db, application_id, staff_id, staff=True)
    document_store.lock_application_vacancy(db, application)
    document_store.application(db, application_id, lock=True)
    application = documents.owned(db, application_id, staff_id, staff=True)
    config = assessment_access.external_configuration(db, application)
    if config is None:
        raise documents.DocumentError(409, "Assessment links require an active external application.")
    invite = store.by_application(db, application_id)
    if invite is None:
        invite = store.add(db, application_id, token_urlsafe(32))
        audit.record(db, "external.assessment_invite_created", actor_id=staff_id, vacancy_id=application.vacancy_id,
                     application_id=application_id, configuration_id=config.id)
    token = invite.token
    db.commit()
    return {"path": f"/assessment/invite/{token}"}


def resolve(db, token):
    invite = store.by_token(db, token)
    if invite is None:
        raise documents.DocumentError(404, "Assessment invite is unavailable.")
    return assessment_access.owned(db, invite.application_id, None)


def describe(db, application):
    config = assessment_access.external_configuration(db, application)
    return {"role_title": config.title,
            "completed": {kind: application_policy.result(db, application, kind) is not None for kind in ("disc", "iq")}}
