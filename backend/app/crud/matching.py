"""Scoped screening persistence; services enforce input and access invariants."""
from sqlalchemy import select
from app.models import ScreeningResult, ProcessingJob, EvidenceExtraction

def result(db,job_id):
    return db.scalar(select(ScreeningResult).where(ScreeningResult.job_id==job_id))

def results(db,application_id,document_id):
    return list(db.scalars(select(ScreeningResult).where(ScreeningResult.application_id==application_id,
        ScreeningResult.document_id==document_id).order_by(ScreeningResult.id.desc()).limit(100)))

def recent_jobs(db,application_id,document_id):
    return list(db.scalars(select(ProcessingJob).where(ProcessingJob.application_id==application_id,
        ProcessingJob.task_type=="resume.match",ProcessingJob.payload["document_id"].as_integer()==document_id)
        .order_by(ProcessingJob.id.desc()).limit(100)))

def level_jobs(db,application_id,document_id):
    """Every level this resume version was scored at: side-by-side comparisons and earlier screenings, newest first."""
    return list(db.scalars(select(ProcessingJob).where(ProcessingJob.application_id==application_id,
        ProcessingJob.task_type.in_(("resume.compare","resume.match")),ProcessingJob.payload["document_id"].as_integer()==document_id)
        .order_by(ProcessingJob.id.desc()).limit(50)))


def comparison_jobs(db,application_id,document_id):
    """Side-by-side level comparisons for one resume version, newest first."""
    return list(db.scalars(select(ProcessingJob).where(ProcessingJob.application_id==application_id,
        ProcessingJob.task_type=="resume.compare",ProcessingJob.payload["document_id"].as_integer()==document_id)
        .order_by(ProcessingJob.id.desc()).limit(50)))

def add(db,job,snapshot,calculation,superseded):
    row=ScreeningResult(job_id=job.id,application_id=snapshot.application_id,configuration_id=snapshot.configuration_id,
        document_id=snapshot.document_id,document_version=snapshot.document_version,extraction_id=snapshot.extraction_id,
        superseded_at_completion=superseded,calculation=calculation)
    db.add(row);db.flush();return row


def extraction_for_document(db, extraction_id, document_id, document):
    return db.scalar(select(EvidenceExtraction).where(EvidenceExtraction.id==extraction_id,
            EvidenceExtraction.document_id==document_id,EvidenceExtraction.document_version==document.version))


def place(application, level, source, years):
    """Record the level an application is scored against (multi-level vacancies only)."""
    application.level, application.level_source, application.experience_years = level, source, years
