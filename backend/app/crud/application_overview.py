"""Latest screening/decision labels for global application-table filtering.
Assessment records are intentionally absent from these expressions.
"""
from sqlalchemy import select,func,case,and_,cast,Numeric
from app.models import ApplicationScreeningContext,VacancyConfiguration,Vacancy,EvidenceExtraction,Application,ScreeningRecommendation,ScreeningDecision,ScreeningResult,Document,EligibilitySubmission,ProcessingJob

def latest(model,field):
    return select(field).where(model.application_id==Application.id).order_by(model.id.desc()).limit(1).correlate(Application).scalar_subquery()

def labels():
    category=latest(ScreeningRecommendation,ScreeningRecommendation.category)
    current=and_(category.is_not(None),
        latest(ScreeningRecommendation,ScreeningRecommendation.screening_result_id)==latest(ScreeningResult,ScreeningResult.id),
        latest(ScreeningResult,ScreeningResult.document_id)==latest(Document,Document.id),
        func.coalesce(latest(ScreeningRecommendation,ScreeningRecommendation.eligibility_submission_id),-1)==func.coalesce(latest(EligibilitySubmission,EligibilitySubmission.id),-1))
    status=select(ProcessingJob.status).where(ProcessingJob.application_id==Application.id,
        ProcessingJob.task_type.in_(['resume.extract','resume.match','resume.recommend','resume.validate'])).order_by(ProcessingJob.id.desc()).limit(1).correlate(Application).scalar_subquery()
    recommendation=case((and_(current,func.coalesce(status,'succeeded')=='succeeded'),category),else_='processing_issue')
    decision=func.coalesce(latest(ScreeningDecision,ScreeningDecision.outcome),'not_reviewed')
    return recommendation,decision

def statement(recommendation,decision):
    r,d=labels();query=select(Application)
    if recommendation!='all':query=query.where(r==recommendation)
    if decision!='all':query=query.where(d==decision)
    return query

def for_application(db,identifier):
    r,d=labels()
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


def scored_statement(recommendation, decision, configuration_id=None, score_order="default"):
    query = statement(recommendation, decision)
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


def score_scopes(db, include_archived=False):
    query = select(VacancyConfiguration.id.label("configuration_id"), VacancyConfiguration.version,
        Vacancy.id.label("vacancy_id"), Vacancy.title).join(Vacancy, Vacancy.id == VacancyConfiguration.vacancy_id).join(
        ApplicationScreeningContext, ApplicationScreeningContext.configuration_id == VacancyConfiguration.id).join(
        Application, Application.id == ApplicationScreeningContext.application_id).where(
        ApplicationScreeningContext.deleted_at.is_(None), VacancyConfiguration.deleted_at.is_(None),
        Vacancy.deleted_at.is_(None))
    if not include_archived:
        query = query.where(Application.deleted_at.is_(None))
    return [dict(row) for row in db.execute(query.distinct().order_by(Vacancy.title, VacancyConfiguration.id)
        .execution_options(include_deleted=include_archived)).mappings()]
