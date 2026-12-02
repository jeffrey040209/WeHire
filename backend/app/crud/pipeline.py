from sqlalchemy import select
from app.models.pipeline import RecruitmentRun

def by_scope(db,key):
    return db.scalar(select(RecruitmentRun).where(RecruitmentRun.scope_key==key).with_for_update())

def for_vacancy(db,vacancy_id):
    return list(db.scalars(select(RecruitmentRun).where(RecruitmentRun.vacancy_id==vacancy_id).order_by(RecruitmentRun.id.desc()).limit(100)))
