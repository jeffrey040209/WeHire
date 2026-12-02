"""Pin an application's configuration once; never silently switch requirements."""
from app.crud import eligibility as _persistence
from app.crud import eligibility as store
from app.services import audit

class ContextError(Exception):
    def __init__(self,status,detail):self.status,self.detail=status,detail


def pinned(db,application):
    binding=store.binding(db,application.id)
    if binding is None:return None
    if binding.deleted_at is not None:raise ContextError(409,"Application configuration is archived; contact recruitment")
    return store.configuration(db,binding.configuration_id)


def pin(db,application,configuration,actor_id,basis):
    existing=store.binding(db,application.id)
    if existing is not None:
        if existing.deleted_at is not None or existing.configuration_id!=configuration.id:
            raise ContextError(409,"This application is already bound to different requirements; it cannot switch automatically")
        return existing
    if configuration.vacancy_id!=application.vacancy_id or configuration.status!="approved" or actor_id!=application.candidate_user_id:
        raise ContextError(409,"Choose approved requirements for your own application")
    record=_persistence.make_context(application_id=application.id,vacancy_id=application.vacancy_id,
        configuration_id=configuration.id,bound_by=actor_id,basis=basis)
    _persistence.add_record(db, record);db.flush()
    audit.record(db,"application.configuration_bound",actor_id=actor_id,vacancy_id=application.vacancy_id,
        application_id=application.id,configuration_id=configuration.id)
    return record
