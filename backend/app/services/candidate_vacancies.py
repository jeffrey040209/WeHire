"""Candidate self-application: session identity, active approval and atomic ownership."""
from sqlalchemy.exc import IntegrityError
from app.crud import candidate_vacancies as store
from app.schemas.candidate_vacancy import CandidateVacancy, SelfApplicationResult
from app.services import audit,application_context

class CandidateVacancyError(Exception):
    def __init__(self,status,detail):self.status,self.detail=status,detail

def view(config):
    return CandidateVacancy(id=config.vacancy_id,**{key:getattr(config,key) for key in store.SAFE_FIELDS})

def listing(db, query, limit, offset):
    rows,total=store.page(db,query.strip(),limit,offset)
    return {"items":[view(row) for row in rows],"total":total,"limit":limit,"offset":offset}

def detail(db, vacancy_id):
    record=store.approved(db,vacancy_id)
    if record is None:raise CandidateVacancyError(404,"Vacancy is unavailable or not accepting applications")
    return view(record)

def result(record, config, created):
    return SelfApplicationResult(application_id=record.id,vacancy_id=record.vacancy_id,
        role_title=config.title,created=created,resume_url=f"/candidate/resume?application_id={record.id}")

def apply(db, auth, vacancy_id):
    # Same lock as approval, vacancy archival and resume uploads. Concurrent applications
    # to this vacancy serialize; the existing database unique constraint is the final guard.
    if store.lock_vacancy(db,vacancy_id) is None:
        raise CandidateVacancyError(404,"Vacancy is unavailable or not accepting applications")
    config=store.approved(db,vacancy_id)
    if config is None:raise CandidateVacancyError(404,"Vacancy is unavailable or not accepting applications")
    existing=store.application(db,auth.user.id,vacancy_id)
    if existing is not None and existing.deleted_at is not None:
        raise CandidateVacancyError(409,"Your previous application is archived. Contact recruitment for assistance; it cannot be reopened automatically.")
    created=existing is None
    try:
        record=existing if existing is not None else store.create(db,auth.user.id,vacancy_id)
        if created:application_context.pin(db,record,config,auth.user.id,"self_application")
        pinned=application_context.pinned(db,record)
        config=pinned or config
        audit.record(db,"application.self_applied" if created else "application.reused",actor_id=auth.user.id,
            vacancy_id=vacancy_id,application_id=record.id,configuration_id=config.id)
        db.commit()
    except IntegrityError:
        # Defensive fallback for engines without row locking. Never treat other integrity
        # failures as successful applications or restore archived ownership.
        db.rollback()
        record=store.application(db,auth.user.id,vacancy_id)
        config=store.approved(db,vacancy_id)
        if record is None or record.deleted_at is not None or config is None:
            raise CandidateVacancyError(409,"Application changed concurrently; refresh and try again") from None
        return result(record,application_context.pinned(db,record) or config,False)
    return result(record,config,created)
