"""Latest screening/decision labels for global application-table filtering.
Assessment records are intentionally absent from these expressions.
"""
from sqlalchemy import select,func,case,and_
from app.models import Application,ScreeningRecommendation,ScreeningDecision,ScreeningResult,Document,EligibilitySubmission,ProcessingJob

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
