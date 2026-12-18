"""Latest screening/decision labels for global application-table filtering.
Assessment records are intentionally absent from these expressions.
"""
from sqlalchemy import select,func,case,and_,cast,Numeric,exists
from sqlalchemy.orm import aliased
from app.models import ApplicationScreeningContext,VacancyConfiguration,Vacancy,EvidenceExtraction,Application,ScreeningRecommendation,ScreeningDecision,ScreeningResult,Document,EligibilitySubmission,ProcessingJob,ScreeningValidation,VacancyLifecycle
from app.schemas.quality import contradicted as answer_contradicted

SCREENING_IN_PROGRESS = 'screening_in_progress'
SCREENING_TASKS = ('resume.extract', 'resume.match', 'resume.recommend', 'resume.validate')

def latest(model,field):
    return select(field).where(model.application_id==Application.id).order_by(model.id.desc()).limit(1).correlate(Application).scalar_subquery()

def screening_job_scope(document_id):
    return (
        ProcessingJob.application_id == Application.id,
        ProcessingJob.deleted_at.is_(None),
        ProcessingJob.task_type.in_(SCREENING_TASKS),
        ProcessingJob.payload['document_id'].as_integer() == document_id,
    )

def screening_in_progress(document_id):
    return exists(select(ProcessingJob.id).where(*screening_job_scope(document_id),
        ProcessingJob.status.in_(('queued', 'running'))).correlate(Application))

def is_screening_in_progress(db, application_id, document_id):
    return db.scalar(select(screening_in_progress(document_id)).select_from(Application).where(Application.id == application_id))

def contradicted_applications(db, application_ids=None):
    """Applications whose current recommendation's latest quality check found a mandatory answer contradicted by the
    resume. The review page treats these as a requirement check (services/review.view), so counts and filters must too.
    Evaluated with the same rule in Python: the issue list is JSON and is not portable to filter in SQL."""
    newer=aliased(ScreeningRecommendation);later=aliased(ScreeningValidation)
    query=select(ScreeningValidation).join(ScreeningRecommendation,ScreeningRecommendation.id==ScreeningValidation.recommendation_id).where(
        ~exists().where(newer.application_id==ScreeningRecommendation.application_id,newer.id>ScreeningRecommendation.id,newer.deleted_at.is_(None)),
        ~exists().where(later.recommendation_id==ScreeningValidation.recommendation_id,later.id>ScreeningValidation.id,later.deleted_at.is_(None)))
    if application_ids is not None:query=query.where(ScreeningValidation.application_id.in_(application_ids))
    return {row.application_id for row in db.scalars(query) if answer_contradicted(row)}

def labels(contradicted=()):
    """contradicted: IDs from contradicted_applications(); a current recommendation for them reads as requirement_check."""
    document_id=active_latest(Document,Document.id,Document.application_id==Application.id)
    category=latest(ScreeningRecommendation,ScreeningRecommendation.category)
    current=and_(category.is_not(None),
        latest(ScreeningRecommendation,ScreeningRecommendation.screening_result_id)==latest(ScreeningResult,ScreeningResult.id),
        latest(ScreeningResult,ScreeningResult.document_id)==document_id,
        func.coalesce(latest(ScreeningRecommendation,ScreeningRecommendation.eligibility_submission_id),-1)==func.coalesce(latest(EligibilitySubmission,EligibilitySubmission.id),-1))
    status=active_latest(ProcessingJob,ProcessingJob.status,*screening_job_scope(document_id))
    if contradicted:
        category=case((and_(Application.id.in_(sorted(contradicted)),category!='processing_issue'),'requirement_check'),else_=category)
    recommendation=case((screening_in_progress(document_id),SCREENING_IN_PROGRESS),
        (and_(current,func.coalesce(status,'succeeded')=='succeeded'),category),else_='processing_issue')
    decision=func.coalesce(latest(ScreeningDecision,ScreeningDecision.outcome),'not_reviewed')
    return recommendation,decision

def statement(recommendation,decision,contradicted=()):
    r,d=labels(contradicted);query=select(Application)
    if recommendation!='all':query=query.where(r==recommendation)
    if decision!='all':query=query.where(d==decision)
    return query

def for_application(db,identifier):
    r,d=labels(contradicted_applications(db,[identifier]))
    return db.execute(select(r.label('recommendation'),d.label('decision')).select_from(Application).where(Application.id==identifier).execution_options(include_deleted=True)).mappings().one()


def active_latest(model, field, *conditions):
    return select(field).where(model.deleted_at.is_(None), *conditions).order_by(
        model.id.desc()).limit(1).correlate(Application).scalar_subquery()


def score_expression():
    """Only the latest successful matching of the pinned, current document/evidence."""
    document_id = active_latest(Document, Document.id, Document.application_id == Application.id)
    extraction_id = active_latest(EvidenceExtraction, EvidenceExtraction.id,
        EvidenceExtraction.document_id == document_id)
    matching_job = active_latest(ProcessingJob, ProcessingJob.id,
        ProcessingJob.application_id == Application.id, ProcessingJob.task_type == "resume.match")
    source_job = active_latest(ProcessingJob, ProcessingJob.status,
        ProcessingJob.application_id == Application.id,
        ProcessingJob.task_type.in_(["resume.extract", "resume.match"]))
    return select(ScreeningResult.calculation).join(ProcessingJob, ProcessingJob.id == ScreeningResult.job_id).join(
        ApplicationScreeningContext, ApplicationScreeningContext.application_id == ScreeningResult.application_id).where(
        ScreeningResult.application_id == Application.id,
        ScreeningResult.deleted_at.is_(None), ProcessingJob.deleted_at.is_(None),
        ApplicationScreeningContext.deleted_at.is_(None),
        ScreeningResult.configuration_id == ApplicationScreeningContext.configuration_id,
        ScreeningResult.document_id == document_id, ScreeningResult.extraction_id == extraction_id,
        ScreeningResult.superseded_at_completion.is_(False), ProcessingJob.status == "succeeded",
        ScreeningResult.job_id == matching_job, source_job == "succeeded",
    ).order_by(ScreeningResult.id.desc()).limit(1).correlate(Application).scalar_subquery()


def scored_statement(recommendation, decision, configuration_id=None, score_order="default", contradicted=()):
    query = statement(recommendation, decision, contradicted)
    if configuration_id is not None:
        query = query.where(Application.id.in_(select(ApplicationScreeningContext.application_id).where(
            ApplicationScreeningContext.configuration_id == configuration_id,
            ApplicationScreeningContext.deleted_at.is_(None))))
    if score_order != "default":
        # JSON extraction stays numeric: 9.00 must sort below 80.00. Partial totals
        # remain NULL and are never normalised into comparable complete scores.
        score = cast(score_expression()["final_total"].as_string(), Numeric(8, 2))
        query = query.order_by((score.desc() if score_order == "desc" else score.asc()).nulls_last())
    return query


def score_for_application(db, identifier):
    return db.scalar(select(score_expression()).select_from(Application).where(Application.id == identifier))


def archived_vacancy_ids():
    """Staff-archived vacancies: their applications count as archived in the global table."""
    return select(VacancyLifecycle.vacancy_id).where(VacancyLifecycle.status == "archived")


def open_application_count(db, vacancy_id):
    """Active applications still in play (not reviewed, on hold or shortlisted), i.e. not rejected."""
    _, decision = labels()
    return db.scalar(select(func.count()).select_from(Application).where(
        Application.vacancy_id == vacancy_id, decision != "reject"))


def score_scopes(db, include_archived=False):
    query = select(VacancyConfiguration.id.label("configuration_id"), VacancyConfiguration.version,
        Vacancy.id.label("vacancy_id"), Vacancy.title,
        func.coalesce(VacancyLifecycle.is_external, False).label("is_external"),
        (func.coalesce(VacancyLifecycle.status, "") == "archived").label("vacancy_archived")).join(
        Vacancy, Vacancy.id == VacancyConfiguration.vacancy_id).outerjoin(
        VacancyLifecycle, VacancyLifecycle.vacancy_id == Vacancy.id).join(
        ApplicationScreeningContext, ApplicationScreeningContext.configuration_id == VacancyConfiguration.id).join(
        Application, Application.id == ApplicationScreeningContext.application_id).where(
        ApplicationScreeningContext.deleted_at.is_(None), VacancyConfiguration.deleted_at.is_(None),
        Vacancy.deleted_at.is_(None))
    if not include_archived:
        query = query.where(Application.deleted_at.is_(None), Vacancy.id.not_in(archived_vacancy_ids()))
    return [dict(row) for row in db.execute(query.distinct().order_by(Vacancy.title, VacancyConfiguration.id)
        .execution_options(include_deleted=include_archived)).mappings()]
