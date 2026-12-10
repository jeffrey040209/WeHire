"""Real PostgreSQL concurrent candidate answer requests; no LLM requests."""
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
import pytest
from sqlalchemy import select,func
from test_jobs_postgresql import queue
from test_admin_concurrency import isolated_admin_engine
from test_questionnaires_postgresql import prepare
from app.core.security import password_hasher
from app.crud import jobs as job_store,questionnaires as questionnaire_store
from app.models import User,Role,UserRole,EligibilitySubmission,CandidateMandatoryAnswer,AuditEvent
from app.schemas.questionnaire import GenerationRequest,QuestionnaireSnapshot,PublishRequest
from app.schemas.eligibility import SubmitAnswers
from app.services import questionnaires,eligibility,candidate_vacancies


def ready(q,monkeypatch):
    vid,cid=prepare(q,monkeypatch)
    with q.sessions() as db:
        hr=SimpleNamespace(user=job_store.user(db,q.user_id),roles=frozenset({"hr"}))
        jid=questionnaires.enqueue(db,hr,vid,cid,GenerationRequest(),"eligibility-concurrency-fixture")["id"]
        job=job_store.get(db,jid);snap=QuestionnaireSnapshot.model_validate(job.payload)
        result={"configuration_id":cid,"source_revision":snap.source_revision,"draft":{"questions":[{"rule_id":r.rule_id,"question":"Do you hold the approved certification?","combination":"all"} for r in snap.rules],"review_flags":[]},"provider":snap.provider,"model":snap.model,"model_calls":1}
        qid=questionnaires.finish(db,job,result)["questionnaire_id"];db.commit()
        questionnaires.publish(db,hr,vid,cid,qid,PublishRequest(review_confirmed=True))
        candidate=User(email="candidate-answers@example.com",password_hash=password_hasher.hash("synthetic-only"));db.add(candidate);db.flush()
        db.add(UserRole(user_id=candidate.id,role_id=db.scalar(select(Role.id).where(Role.name=="candidate"))));db.commit()
        auth=SimpleNamespace(user=candidate,roles=frozenset({"candidate"}))
        app=candidate_vacancies.apply(db,auth,vid).application_id
        questions=[item.id for item in questionnaire_store.items(db,qid) if item.kind=="question"]
        return app,candidate.id,SubmitAnswers(configuration_id=cid,questionnaire_id=qid,answers=[{"question_id":question,"answer":"yes"} for question in questions])


def test_concurrent_answer_replay_and_conflicting_update(queue,monkeypatch):
    q=queue;app,uid,payload=ready(q,monkeypatch)
    def save(_):
        with q.sessions() as db:return eligibility.submit(db,app,uid,payload,"concurrent-answer-001")["submission_id"]
    with ThreadPoolExecutor(max_workers=6) as pool:ids=list(pool.map(save,range(6)))
    assert len(set(ids))==1
    with q.sessions() as db:
        assert db.scalar(select(func.count()).select_from(EligibilitySubmission))==1
        assert db.scalar(select(func.count()).select_from(CandidateMandatoryAnswer))==len(payload.answers)
        assert db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.action=="eligibility.evaluated"))==1
    changed=SubmitAnswers.model_validate({**payload.model_dump(),"previous_submission_id":ids[0]})
    def conflict(number):
        with q.sessions() as db:
            try:eligibility.submit(db,app,uid,changed,"concurrent-answer-update-"+str(number));return 200
            except eligibility.EligibilityError as e:return e.status
    with ThreadPoolExecutor(max_workers=2) as pool:assert sorted(pool.map(conflict,range(2)))==[200,409]
    with q.sessions() as db:assert db.scalar(select(func.count()).select_from(EligibilitySubmission))==2
