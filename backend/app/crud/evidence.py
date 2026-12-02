"""Evidence persistence; transaction and permission decisions belong to services."""
from sqlalchemy import select
from app.models import CandidateEvidence, EvidenceExtraction, EvidenceSource, ProcessingJob, Vacancy, VacancyConfiguration

def runs(db, document_id):
    return list(db.scalars(select(EvidenceExtraction).where(EvidenceExtraction.document_id==document_id).order_by(EvidenceExtraction.id.desc())))

def sources(db, extraction_id):
    return list(db.scalars(select(EvidenceSource).where(EvidenceSource.extraction_id==extraction_id).order_by(EvidenceSource.id)))

def facts(db, extraction_id):
    return list(db.scalars(select(CandidateEvidence).where(CandidateEvidence.extraction_id==extraction_id).order_by(CandidateEvidence.id)))

def recent_jobs(db, app_id, document_id):
    return list(db.scalars(select(ProcessingJob).where(ProcessingJob.application_id==app_id,
        ProcessingJob.task_type=="resume.extract", ProcessingJob.payload["document_id"].as_integer()==document_id).order_by(ProcessingJob.id.desc()).limit(100)))

def add(db, job, result):
    run = EvidenceExtraction(job_id=job.id, document_id=result.document_id, document_version=result.document_version,
        parser_version=result.parser_version,
        provider=result.provider, model=result.model, superseded_at_completion=result.superseded_at_completion)
    db.add(run)
    db.flush()
    references = {}
    for item in result.segments:
        source = EvidenceSource(extraction_id=run.id, segment_key=item.key, location=item.location,
            page=item.page, method=item.method, text=item.text)
        db.add(source)
        db.flush()
        references[item.key] = source.id
    for kind in ("skills", "employment", "projects", "education"):
        for number, item in enumerate(getattr(result.evidence, kind), 1):
            db.add(CandidateEvidence(extraction_id=run.id, category=kind, ordinal=number,
                fields=item.model_dump(exclude={"citations"}), citations=[{
                    "source_id":references[c.segment_key], **c.model_dump()} for c in item.citations]))
    db.flush()
    return run


def enqueue_config(db, document):
    return db.get(VacancyConfiguration,document.configuration_id)

def lock_application_vacancy(db, application):
    return db.scalar(select(Vacancy).where(Vacancy.id==application.vacancy_id).with_for_update().execution_options(populate_existing=True))
