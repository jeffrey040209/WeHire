"""Concurrent uploads against fresh isolated PostgreSQL schemas; no production data."""
from concurrent.futures import ThreadPoolExecutor
from sqlalchemy import func,select
from test_jobs_postgresql import queue  # noqa: F401
from test_admin_concurrency import isolated_admin_engine  # noqa: F401
from test_vacancies import brief,seed_scorecard
from test_documents import pdf
from app.core.security import password_hasher
from app.models import Application,User,Document,DocumentContent,ResumeUploadReceipt
from app.schemas.vacancy import RoleBriefInput
from app.services import vacancies,documents


def test_concurrent_retries_and_replacements_are_atomic(queue):
    q=queue
    with q.sessions() as db:
        record=vacancies.create(db,RoleBriefInput(**brief()),q.user_id)
        cid=record["versions"][0]["id"];vid=record["id"]
        record=seed_scorecard(db,vid,cid,q.user_id)
        vacancy=vacancies.scoped(db,vid,q.user_id,lock=True)
        config=vacancies.get_version(db,vacancy,cid)
        vacancies.approve(db,vacancy,config,config.revision,q.user_id)
        candidate=User(email="resume-owner@example.com",password_hash=password_hasher.hash("synthetic-password"))
        db.add(candidate);db.flush()
        application=Application(candidate_user_id=candidate.id,vacancy_id=vid)
        db.add(application);db.commit();app_id,user_id=application.id,candidate.id
    data=pdf()
    def upload(_):
        with q.sessions() as db:return documents.upload(db,app_id,user_id,"resume.pdf",data,"pdf","concurrent-upload-001")["document"]["id"]
    with ThreadPoolExecutor(max_workers=4) as pool:identifiers=list(pool.map(upload,range(4)))
    assert len(set(identifiers))==1
    with q.sessions() as db:
        assert db.scalar(select(func.count()).select_from(Document))==1
        assert db.scalar(select(func.count()).select_from(DocumentContent))==1
        assert db.scalar(select(func.count()).select_from(ResumeUploadReceipt))==1
    def replace(i):
        with q.sessions() as db:
            try:
                documents.upload(db,app_id,user_id,"resume.pdf",pdf(pages=i+2),"pdf",f"replacement-request-{i}")
            except documents.DocumentError as error:
                return error.status
    with ThreadPoolExecutor(max_workers=4) as pool:assert list(pool.map(replace,range(4)))==[409]*4
    with q.sessions() as db:
        assert [r.version for r in documents.store.versions(db,app_id)]==[1]
        assert db.scalar(select(func.count()).select_from(DocumentContent))==1
