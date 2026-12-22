"""Candidate self-application: session identity, active approval and atomic ownership."""
from sqlalchemy.exc import IntegrityError
from app.crud import candidate_vacancies as store
from app.schemas.candidate_vacancy import CandidateVacancy, SelfApplicationResult
from app.services import audit,application_context,application_policy,disc_fit
from app.core.security import now
from app.core.datetime_display import display_datetime
from app.schemas.profile import profile_complete

class CandidateVacancyError(Exception):
    def __init__(self,status,detail):self.status,self.detail=status,detail

def view(config, *, intake_closed=False):
    return CandidateVacancy(id=config.vacancy_id, intake_closed=intake_closed,**{key:getattr(config,key) for key in store.SAFE_FIELDS})

def listing(db, query, limit, offset):
    rows,total=store.page(db,query.strip(),limit,offset)
    return {"items":[view(row) for row in rows],"total":total,"limit":limit,"offset":offset}

def detail(db, vacancy_id):
    record=store.detail(db,vacancy_id)
    if record is None:raise CandidateVacancyError(404,"Vacancy is unavailable or not accepting applications")
    config, closed = record
    return view(config, intake_closed=closed)

def result(record, config, created):
    return SelfApplicationResult(application_id=record.id,vacancy_id=record.vacancy_id,
        role_title=config.title,created=created,reapply_available_at=display_datetime(application_policy.reapply_at(record.created_at)),resume_url=f"/candidate/resume?application_id={record.id}")

def apply(db, auth, vacancy_id):
    # Same lock as approval, vacancy archival and resume uploads. Concurrent applications
    # to this vacancy serialize, including concurrent reapplications at the cutoff.
    if store.lock_vacancy(db,vacancy_id) is None:
        raise CandidateVacancyError(404,"Vacancy is unavailable or not accepting applications")
    config=store.open_for_applications(db,vacancy_id)
    if config is None:raise CandidateVacancyError(404,"Vacancy is unavailable or not accepting applications")
    existing=store.application(db,auth.user.id,vacancy_id)
    eligible = existing is None or now() >= application_policy.reapply_at(existing.created_at)
    if existing is not None and existing.deleted_at is not None and not eligible:
        raise CandidateVacancyError(409, f"You can apply again from {display_datetime(application_policy.reapply_at(existing.created_at))} (Asia/Kuala_Lumpur).")
    created=eligible
    # Staff see candidates by name and contact number, so a new application needs a complete profile.
    if created and not profile_complete(auth.user):
        raise CandidateVacancyError(409,"Add your first name, last name and contact number before applying.")
    try:
        record=store.create(db,auth.user.id,vacancy_id,created_at=now()) if created else existing
        if created:
            application_context.pin(db,record,config,auth.user.id,"self_application")
            # A DISC result reused from another role still needs reading against this one.
            if application_policy.reused(db,record,"disc"):
                disc_fit.enqueue(db,record,auth.user.id,"application",automatic=True)
        pinned=application_context.pinned(db,record)
        config=pinned or config
        audit.record(db,"application.self_applied" if created else "application.reused",actor_id=auth.user.id,
            vacancy_id=vacancy_id,application_id=record.id,configuration_id=config.id)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise CandidateVacancyError(409,"Application changed concurrently; refresh and try again") from None
    return result(record,config,created)
