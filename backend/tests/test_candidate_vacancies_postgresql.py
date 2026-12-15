"""Real PostgreSQL row locks/uniqueness and application/archive races; no resets."""
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from types import SimpleNamespace
import pytest
from sqlalchemy import select,func
from test_jobs_postgresql import queue  # noqa: F401
from test_admin_concurrency import isolated_admin_engine  # noqa: F401
from test_vacancies import seed_scorecard,brief,publish_questions
from app.crud import jobs as store
from app.models import User,UserRole,Role,Application,VacancyConfiguration,AuditEvent
from app.schemas.vacancy import RoleBriefInput
from app.services import candidate_vacancies as service,vacancies
from app.db.soft_delete import soft_delete


def prepare(q):
    with q.sessions() as db:
        vacancy=vacancies.create(db,RoleBriefInput(**brief()),q.user_id)
        vid=vacancy['id'];cid=vacancy['versions'][0]['id']
        seed_scorecard(db,vid,cid,q.user_id)
        config=db.get(VacancyConfiguration,cid)
        vacancies.approve(db,vacancies.scoped(db,vid,q.user_id),config,config.revision,q.user_id)
        publish_questions(db,vid,cid,q.user_id)
        candidate=User(email='self-apply@example.com',password_hash='unused')
        db.add(candidate);db.flush()
        db.add(UserRole(user_id=candidate.id,role_id=db.scalar(select(Role.id).where(Role.name=='candidate'))));db.commit()
        return vid,candidate.id


def test_concurrent_self_application_creates_one_owned_record(queue):
    q=queue;vid,uid=prepare(q)
    def apply(_):
        with q.sessions() as db:
            return service.apply(db,SimpleNamespace(user=db.get(User,uid)),vid)
    with ThreadPoolExecutor(max_workers=6) as pool:results=list(pool.map(apply,range(6)))
    assert len({r.application_id for r in results})==1
    assert sum(r.created for r in results)==1
    with q.sessions() as db:
        assert db.scalar(select(func.count()).select_from(Application).where(Application.vacancy_id==vid))==1
        assert db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.action=='application.self_applied'))==1
        assert db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.action=='application.reused'))==5
        record=db.scalar(select(Application).where(Application.vacancy_id==vid));soft_delete(db,record);db.commit()
        with pytest.raises(service.CandidateVacancyError) as error:service.apply(db,SimpleNamespace(user=db.get(User,uid)),vid)
        assert error.value.status==409


def test_vacancy_archive_and_apply_serialize(queue):
    q=queue;vid,uid=prepare(q)
    def apply():
        with q.sessions() as db:
            try:return service.apply(db,SimpleNamespace(user=db.get(User,uid)),vid).application_id
            except service.CandidateVacancyError as error:
                assert error.status==404
                return None
    def archive():
        with q.sessions() as db:
            vacancy=vacancies.scoped(db,vid,q.user_id,lock=True)
            vacancies.archive(db,vacancy,actor_id=q.user_id)
    with ThreadPoolExecutor(max_workers=2) as pool:
        a=pool.submit(apply);b=pool.submit(archive);a.result();b.result()
    with q.sessions() as db:
        assert service.listing(db,'',12,0)['total']==0
        with pytest.raises(service.CandidateVacancyError):service.apply(db,SimpleNamespace(user=db.get(User,uid)),vid)
        assert db.scalar(select(func.count()).select_from(Application).where(Application.vacancy_id==vid))<=1


def test_concurrent_reapplication_after_six_months_creates_one_new_attempt(queue,monkeypatch):
    q=queue;vid,uid=prepare(q)
    with q.sessions() as db:
        first=service.apply(db,SimpleNamespace(user=db.get(User,uid)),vid)
        record=db.get(Application,first.application_id)
        record.created_at=datetime(2025,1,31,12,tzinfo=UTC);db.commit()
    monkeypatch.setattr(service,"now",lambda:datetime(2025,7,31,12,tzinfo=UTC))
    def apply(_):
        with q.sessions() as db:return service.apply(db,SimpleNamespace(user=db.get(User,uid)),vid)
    with ThreadPoolExecutor(max_workers=6) as pool:results=list(pool.map(apply,range(6)))
    assert sum(r.created for r in results)==1
    assert len({r.application_id for r in results})==1
    assert results[0].application_id!=first.application_id
    with q.sessions() as db:
        assert db.scalar(select(func.count()).select_from(Application).where(Application.vacancy_id==vid))==2
