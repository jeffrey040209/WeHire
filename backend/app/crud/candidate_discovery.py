"""Persistence only. Services choose the staff scope and professional-evidence policy."""
from sqlalchemy import String, and_, case, cast, func, literal, or_, select
from sqlalchemy.orm import aliased
from app.models import (Application, User, Vacancy, VacancyAssignment,
    Document, EvidenceExtraction, EvidenceSource, CandidateEvidence, ProcessingJob, VacancyConfiguration,
    ScreeningCriterion)
from app.models.candidate_discovery import CandidateEvidenceIndex, CandidateEvidenceChunk


def person_key(application):
    """One key per person, as the Candidates page groups them: a portal applicant's account ("user:<id>"), else the
    email read off an uploaded resume ("email:<address>"), else that one upload ("app:<id>")."""
    return case((application.candidate_user_id.is_not(None), literal("user:") + cast(application.candidate_user_id, String)),
                (application.external_email.is_not(None), literal("email:") + func.lower(application.external_email)),
                else_=literal("app:") + cast(application.id, String))


def eligible(actor_id):
    """The actor's talent pool: current, read resumes of portal applicants (active accounts) and of resumes staff
    uploaded to external vacancies, from the vacancies the actor is assigned to. Archived vacancies count too, as
    on the Candidates page: their read resumes stay in the pool."""
    newer_doc = Document.__table__.alias("newer_candidate_document")
    newer_run = EvidenceExtraction.__table__.alias("newer_candidate_extraction")
    return (select(EvidenceExtraction.id.label("extraction_id"), Document.id.label("document_id"),
        Document.version.label("document_version"), Application.id.label("application_id"),
        Application.candidate_user_id.label("candidate_id"), person_key(Application).label("person"),
        Application.vacancy_id.label("vacancy_id"))
        .select_from(EvidenceExtraction).join(Document, Document.id == EvidenceExtraction.document_id)
        .join(Application, Application.id == Document.application_id)
        .outerjoin(User, User.id == Application.candidate_user_id)
        .join(Vacancy, Vacancy.id == Application.vacancy_id)
        .where(or_(User.is_active.is_(True), and_(Application.candidate_user_id.is_(None), Application.external_name.is_not(None))),
            EvidenceExtraction.superseded_at_completion.is_(False),
            EvidenceExtraction.document_version == Document.version,
            Vacancy.id.in_(select(VacancyAssignment.vacancy_id).where(VacancyAssignment.user_id == actor_id)),
            ~select(newer_doc.c.id).where(newer_doc.c.application_id == Application.id,
                newer_doc.c.version > Document.version).exists(),
            ~select(newer_run.c.id).where(newer_run.c.document_id == Document.id,
                newer_run.c.id > EvidenceExtraction.id).exists()))


def binding(db, actor_id, extraction_id):
    return db.execute(eligible(actor_id).where(EvidenceExtraction.id == extraction_id)).mappings().first()


def outside(person, target_vacancy_id):
    """The person is not already in the target vacancy (same account, or same resume email): matching leaves them out."""
    applied = aliased(Application)
    return ~select(applied.id).where(person_key(applied) == person,
        applied.vacancy_id == target_vacancy_id, applied.deleted_at.is_(None)).exists()


def pool_size(db, actor_id, profile, target_vacancy_id=None):
    """People in the actor's talent pool whose current resume is indexed with this embedding profile: who a search can
    find. With a target vacancy, only people not already in it, as a search for that vacancy counts them."""
    scope = eligible(actor_id).subquery()
    indexed = select(CandidateEvidenceIndex.id).where(CandidateEvidenceIndex.extraction_id == scope.c.extraction_id,
        CandidateEvidenceIndex.profile == profile, CandidateEvidenceIndex.deleted_at.is_(None)).exists()
    query = select(func.count(func.distinct(scope.c.person))).where(indexed)
    if target_vacancy_id is not None:
        query = query.where(outside(scope.c.person, target_vacancy_id))
    return db.scalar(query) or 0


def backfill_page(db, actor_id, after, limit, profile=None):
    """Current resumes in the actor's pool after the cursor. With a profile, only those not yet indexed with it."""
    query = eligible(actor_id).with_only_columns(EvidenceExtraction.id).where(EvidenceExtraction.id > after)
    if profile is not None:
        query = query.where(~select(CandidateEvidenceIndex.id).where(CandidateEvidenceIndex.extraction_id == EvidenceExtraction.id,
            CandidateEvidenceIndex.profile == profile, CandidateEvidenceIndex.deleted_at.is_(None)).exists())
    return list(db.scalars(query.order_by(EvidenceExtraction.id).limit(limit)))


def facts(db, extraction_id):
    return list(db.scalars(select(CandidateEvidence).where(CandidateEvidence.extraction_id == extraction_id)
        .order_by(CandidateEvidence.category, CandidateEvidence.ordinal)))


def sources(db, extraction_id):
    return {row.id: row for row in db.scalars(select(EvidenceSource).where(EvidenceSource.extraction_id == extraction_id))}


def configuration(db, vacancy_id, configuration_id):
    return db.scalar(select(VacancyConfiguration).where(VacancyConfiguration.id == configuration_id,
        VacancyConfiguration.vacancy_id == vacancy_id, VacancyConfiguration.status == "approved"))


def criteria(db, configuration_id):
    return list(db.scalars(select(ScreeningCriterion).where(ScreeningCriterion.configuration_id == configuration_id)
        .order_by(ScreeningCriterion.position)))


def index_for_job(db, job_id):
    return db.scalar(select(CandidateEvidenceIndex).where(CandidateEvidenceIndex.job_id == job_id))


def create_index(db, extraction_id, job_id, profile, chunks, vectors):
    row = CandidateEvidenceIndex(extraction_id=extraction_id, job_id=job_id, profile=profile)
    db.add(row); db.flush()
    for ordinal, (chunk, vector) in enumerate(zip(chunks, vectors), 1):
        db.add(CandidateEvidenceChunk(index_id=row.id, ordinal=ordinal, fact_id=chunk.fact_id,
            source_ids=chunk.source_ids, text=chunk.text, dimensions=profile["dimensions"], vector=vector))
    db.flush()
    return row


def search(db, actor_id, profile, vector, limit, min_similarity, target_vacancy_id, per_person=3):
    scope = eligible(actor_id).subquery()
    newer = aliased(CandidateEvidenceIndex)
    # CASE guarantees cosine is never evaluated against a different dimension, even if the
    # PostgreSQL planner reorders other predicates across old/new embedding profiles.
    distance = case((CandidateEvidenceChunk.dimensions == profile["dimensions"],
        CandidateEvidenceChunk.vector.cosine_distance(vector)), else_=None)
    # Authorization, liveness, latest versions/extractions/index and profile all precede LIMIT/distance search.
    ranked = (select(CandidateEvidenceChunk.id.label("chunk_id"), scope.c.person, scope.c.application_id,
        scope.c.document_id, scope.c.document_version, scope.c.extraction_id, distance.label("distance"),
        func.row_number().over(partition_by=scope.c.person,
            order_by=(distance, CandidateEvidenceChunk.id)).label("person_position"))
        .join(CandidateEvidenceIndex, CandidateEvidenceIndex.id == CandidateEvidenceChunk.index_id)
        .join(CandidateEvidence, CandidateEvidence.id == CandidateEvidenceChunk.fact_id)
        .join(scope, scope.c.extraction_id == CandidateEvidenceIndex.extraction_id)
        .where(CandidateEvidence.extraction_id == scope.c.extraction_id,
            CandidateEvidenceIndex.profile == profile, CandidateEvidenceChunk.dimensions == profile["dimensions"],
            ~select(newer.id).where(newer.extraction_id == CandidateEvidenceIndex.extraction_id,
                newer.profile == profile, newer.id > CandidateEvidenceIndex.id, newer.deleted_at.is_(None)).exists(),
            distance <= 1 - min_similarity,
            outside(scope.c.person, target_vacancy_id))
        .subquery())
    # Apply the per-person cap BEFORE the global chunk limit, preventing one long resume crowding out others.
    query = (select(CandidateEvidenceChunk, ranked.c.person, ranked.c.application_id,
        ranked.c.document_id, ranked.c.document_version, ranked.c.extraction_id, ranked.c.distance)
        .join(ranked, ranked.c.chunk_id == CandidateEvidenceChunk.id)
        .where(ranked.c.person_position <= per_person)
        .order_by(ranked.c.distance, CandidateEvidenceChunk.id).limit(limit))
    return list(db.execute(query))
