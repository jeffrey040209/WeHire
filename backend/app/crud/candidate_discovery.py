"""Persistence only. Services choose the staff scope and professional-evidence policy."""
from sqlalchemy import case, select, func
from sqlalchemy.orm import aliased
from app.models import (Application, User, Vacancy, VacancyAssignment, VacancyLifecycle,
    Document, EvidenceExtraction, EvidenceSource, CandidateEvidence, ProcessingJob, VacancyConfiguration,
    ScreeningCriterion)
from app.models.candidate_discovery import CandidateEvidenceIndex, CandidateEvidenceChunk


def eligible(actor_id):
    newer_doc = Document.__table__.alias("newer_candidate_document")
    newer_run = EvidenceExtraction.__table__.alias("newer_candidate_extraction")
    return (select(EvidenceExtraction.id.label("extraction_id"), Document.id.label("document_id"),
        Document.version.label("document_version"), Application.id.label("application_id"),
        Application.candidate_user_id.label("candidate_id"), Application.vacancy_id.label("vacancy_id"))
        .select_from(EvidenceExtraction).join(Document, Document.id == EvidenceExtraction.document_id)
        .join(Application, Application.id == Document.application_id)
        .join(User, User.id == Application.candidate_user_id)
        .join(Vacancy, Vacancy.id == Application.vacancy_id)
        .join(VacancyLifecycle, VacancyLifecycle.vacancy_id == Vacancy.id)
        .where(User.is_active.is_(True), VacancyLifecycle.status != "archived",
            EvidenceExtraction.superseded_at_completion.is_(False),
            EvidenceExtraction.document_version == Document.version,
            Vacancy.id.in_(select(VacancyAssignment.vacancy_id).where(VacancyAssignment.user_id == actor_id)),
            ~select(newer_doc.c.id).where(newer_doc.c.application_id == Application.id,
                newer_doc.c.version > Document.version).exists(),
            ~select(newer_run.c.id).where(newer_run.c.document_id == Document.id,
                newer_run.c.id > EvidenceExtraction.id).exists()))


def binding(db, actor_id, extraction_id):
    return db.execute(eligible(actor_id).where(EvidenceExtraction.id == extraction_id)).mappings().first()


def backfill_page(db, actor_id, after, limit):
    return list(db.scalars(eligible(actor_id).with_only_columns(EvidenceExtraction.id)
        .where(EvidenceExtraction.id > after).order_by(EvidenceExtraction.id).limit(limit)))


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
    ranked = (select(CandidateEvidenceChunk.id.label("chunk_id"), scope.c.candidate_id, scope.c.application_id,
        scope.c.document_id, scope.c.document_version, scope.c.extraction_id, distance.label("distance"),
        func.row_number().over(partition_by=scope.c.candidate_id,
            order_by=(distance, CandidateEvidenceChunk.id)).label("person_position"))
        .join(CandidateEvidenceIndex, CandidateEvidenceIndex.id == CandidateEvidenceChunk.index_id)
        .join(CandidateEvidence, CandidateEvidence.id == CandidateEvidenceChunk.fact_id)
        .join(scope, scope.c.extraction_id == CandidateEvidenceIndex.extraction_id)
        .where(CandidateEvidence.extraction_id == scope.c.extraction_id,
            CandidateEvidenceIndex.profile == profile, CandidateEvidenceChunk.dimensions == profile["dimensions"],
            ~select(newer.id).where(newer.extraction_id == CandidateEvidenceIndex.extraction_id,
                newer.profile == profile, newer.id > CandidateEvidenceIndex.id, newer.deleted_at.is_(None)).exists(),
            distance <= 1 - min_similarity,
            ~select(Application.id).where(Application.candidate_user_id == scope.c.candidate_id,
                Application.vacancy_id == target_vacancy_id, Application.deleted_at.is_(None)).exists())
        .subquery())
    # Apply the per-person cap BEFORE the global chunk limit, preventing one long resume crowding out others.
    query = (select(CandidateEvidenceChunk, ranked.c.candidate_id, ranked.c.application_id,
        ranked.c.document_id, ranked.c.document_version, ranked.c.extraction_id, ranked.c.distance)
        .join(ranked, ranked.c.chunk_id == CandidateEvidenceChunk.id)
        .where(ranked.c.person_position <= per_person)
        .order_by(ranked.c.distance, CandidateEvidenceChunk.id).limit(limit))
    return list(db.execute(query))
