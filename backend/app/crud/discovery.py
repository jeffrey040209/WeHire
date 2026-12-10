"""Discovery persistence; callers enforce staff identity, visibility and transitions."""
from sqlalchemy import select
from app.models import Application, Document, EvidenceExtraction, User, Vacancy, VacancyLifecycle, VacancyAssignment, VacancyConfiguration
from app.models.discovery import CandidateDiscoveryRun, CandidateDiscoveryResult


def run(db, identifier, *, lock=False):
    query = select(CandidateDiscoveryRun).where(CandidateDiscoveryRun.id == identifier)
    return db.scalar(query.with_for_update().execution_options(populate_existing=True) if lock else query)


def result(db, identifier):
    return db.get(CandidateDiscoveryResult, identifier)


def results(db, run_id):
    return list(db.scalars(select(CandidateDiscoveryResult).where(CandidateDiscoveryResult.run_id == run_id)
        .order_by(CandidateDiscoveryResult.position)))


def history(db, configuration_id, owner_id, limit=20, before_id=None):
    query = select(CandidateDiscoveryRun).where(CandidateDiscoveryRun.configuration_id == configuration_id,
        CandidateDiscoveryRun.requested_by_id == owner_id)
    if before_id is not None: query = query.where(CandidateDiscoveryRun.id < before_id)
    return list(db.scalars(query.order_by(CandidateDiscoveryRun.id.desc()).limit(limit)))


def by_key(db, configuration_id, owner_id, key):
    return db.scalar(select(CandidateDiscoveryRun).where(CandidateDiscoveryRun.configuration_id == configuration_id,
        CandidateDiscoveryRun.requested_by_id == owner_id, CandidateDiscoveryRun.request_key == key)
        .execution_options(include_deleted=True))


def approval_run(db, configuration_id):
    return db.scalar(select(CandidateDiscoveryRun).where(CandidateDiscoveryRun.configuration_id == configuration_id,
        CandidateDiscoveryRun.trigger == "approval").execution_options(include_deleted=True))


def active(db, configuration_id):
    return db.scalar(select(CandidateDiscoveryRun).where(CandidateDiscoveryRun.configuration_id == configuration_id,
        CandidateDiscoveryRun.status.in_(["queued", "running"])))


def create_run(db, **values):
    row = CandidateDiscoveryRun(**values); db.add(row); db.flush(); return row


def create_result(db, **values):
    row = CandidateDiscoveryResult(**values); db.add(row); db.flush(); return row


def latest_approved(db, vacancy_id):
    return db.scalar(select(VacancyConfiguration.id).where(VacancyConfiguration.vacancy_id == vacancy_id,
        VacancyConfiguration.status == "approved").order_by(VacancyConfiguration.version.desc()).limit(1))


def authorized_source(db, actor_id, frozen):
    # Old versions may be viewed as stale history, but never broaden source-vacancy assignments.
    return db.scalar(select(User.id).join(Application, Application.candidate_user_id == User.id)
        .join(Document, Document.application_id == Application.id)
        .join(EvidenceExtraction, EvidenceExtraction.document_id == Document.id)
        .join(Vacancy, Vacancy.id == Application.vacancy_id)
        .join(VacancyLifecycle, VacancyLifecycle.vacancy_id == Vacancy.id)
        .where(User.id == frozen["candidate_id"], User.is_active.is_(True),
            Application.id == frozen["application_id"], Document.id == frozen["document_id"],
            EvidenceExtraction.id == frozen["extraction_id"], VacancyLifecycle.status != "archived",
            Vacancy.id.in_(select(VacancyAssignment.vacancy_id).where(VacancyAssignment.user_id == actor_id)))) is not None


def source_document(db, application_id, document_id):
    return db.scalar(select(Document).where(Document.application_id == application_id, Document.id == document_id))


def source_application(db, application_id):
    return db.get(Application, application_id)
