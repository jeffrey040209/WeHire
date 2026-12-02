"""Checkpointed graph scheduling with fake provider responses only."""
from types import SimpleNamespace
import pytest
from sqlalchemy import select,func
from test_auth import harness
from test_vacancies import created,headers
from test_matching_api import setup as resume_setup
from app.models import RecruitmentRun,GraphCheckpoint,ProcessingJob
from app.services import recruitment_pipeline as pipeline,jobs
from app.crud import jobs as job_store


def test_vacancy_graph_checkpoint_and_replay(harness,monkeypatch):
    h=harness
    # Existing fixtures create a manual draft before opt-in: historical records stay idle.
    vacancy,version,head=created(h)
    assert h.db.scalar(select(func.count()).select_from(RecruitmentRun))==0
    h.settings.recruitment_automation_enabled=True
    monkeypatch.setattr(pipeline,'get_settings',lambda:h.settings)
    from pydantic import SecretStr
    h.settings.dashscope_api_key=SecretStr('synthetic-key')
    from app.services import scorecards,vacancies
    monkeypatch.setattr(scorecards,'get_settings',lambda:h.settings)
    record=vacancies.get_version(h.db,vacancies.scoped(h.db,vacancy['id'],h.users['hr'].id),version['id'])
    pipeline.on_brief(h.db,vacancies.scoped(h.db,vacancy['id'],h.users['hr'].id),record,h.users['hr'].id);h.db.commit()
    run=h.db.scalar(select(RecruitmentRun));assert run.status=='processing'
    assert h.db.scalar(select(func.count()).select_from(GraphCheckpoint))>0
    jid=run.stage_job_id
    pipeline.advance(h.db,run);h.db.commit()
    assert run.stage_job_id==jid
    assert h.db.scalar(select(func.count()).select_from(ProcessingJob))==1

from test_jobs_postgresql import queue  # noqa: F401
from test_admin_concurrency import isolated_admin_engine  # noqa: F401
from test_evidence_postgresql import prepare as prepare_resume,mock
from test_evidence import output
from test_matching_postgresql import response
from app.models import Application,VacancyConfiguration,Document,ScreeningResult
from app.schemas.matching import MatchingSnapshot
from app.services import application_context,matching,review
from app.workers.process_jobs import Worker


def test_upload_graph_extract_match_and_atomic_checkpoint(queue,monkeypatch):
    q=queue;case=prepare_resume(q,monkeypatch);q.settings.recruitment_automation_enabled=True
    monkeypatch.setattr(pipeline,'get_settings',lambda:q.settings)
    monkeypatch.setattr(matching,'get_settings',lambda:q.settings)
    monkeypatch.setattr(review,'get_settings',lambda:q.settings)
    with q.sessions() as db:
        app=db.get(Application,case.app);config=db.get(VacancyConfiguration,case.config)
        application_context.pin(db,app,config,case.candidate,'first_resume')
        pipeline.on_upload(db,app,db.get(Document,case.document));db.commit()
        run=db.scalar(select(RecruitmentRun));jid=run.stage_job_id;rid=run.id
        assert job_store.get(db,jid).task_type=='resume.extract'
        pipeline.on_upload(db,app,db.get(Document,case.document));db.commit();assert run.stage_job_id==jid
    mock(monkeypatch,[output()]);worker=Worker(sessions=q.sessions);worker.register();assert worker.tick()
    with q.sessions() as db:
        run=db.get(RecruitmentRun,rid);nextjob=job_store.get(db,run.stage_job_id)
        assert nextjob.task_type=='resume.match' and nextjob.id!=jid
        snapshot=MatchingSnapshot.model_validate(nextjob.payload)
    mock(monkeypatch,[response(snapshot)]);assert worker.tick()
    mock(monkeypatch,[{'category':'requirement_check','rationale':'Mandatory confirmation remains unknown.','strengths':[],'gaps':[],'human_review_required':True}]);assert worker.tick()
    with q.sessions() as db:
        run=db.get(RecruitmentRun,rid);assert run.status=='ready'
        assert db.scalar(select(func.count()).select_from(ScreeningResult))==1
        assert db.scalar(select(func.count()).select_from(GraphCheckpoint))>3
        count=db.scalar(select(func.count()).select_from(ProcessingJob))
        pipeline.advance(db,run);db.rollback()
        assert db.scalar(select(func.count()).select_from(ProcessingJob))==count

from app.services import vacancies,scorecards,questionnaires
from app.schemas.vacancy import RoleBriefInput
from app.schemas.scorecard import ApplyRequest
from app.schemas.questionnaire import PublishRequest
from test_vacancies import brief
from test_scorecards import output as scorecard_output

@pytest.mark.parametrize('with_rules',[False,True])
def test_vacancy_human_gates_then_question_publication(queue,monkeypatch,with_rules):
    q=queue;q.settings.recruitment_automation_enabled=True
    from pydantic import SecretStr
    q.settings.dashscope_api_key=SecretStr('synthetic-key')
    for module in [pipeline,scorecards,questionnaires]:monkeypatch.setattr(module,'get_settings',lambda:q.settings)
    with q.sessions() as db:
        created=vacancies.create(db,RoleBriefInput(**brief()),q.user_id)
        vid=created['id'];cid=created['versions'][0]['id'];run=db.scalar(select(RecruitmentRun));rid=run.id
        assert run.status=='processing'
    proposal=scorecard_output()
    if with_rules:proposal['mandatory_rules']=[{'name':'Availability','requirement':'Accept full-time work.'}]
    mock(monkeypatch,[proposal]);worker=Worker(sessions=q.sessions);worker.register();assert worker.tick()
    with q.sessions() as db:
        run=db.get(RecruitmentRun,rid);assert run.status=='awaiting_scorecard_review'
        config=db.get(VacancyConfiguration,cid);auth=SimpleNamespace(user=job_store.user(db,q.user_id),roles=frozenset({'hr'}))
        scorecards.apply(db,auth,vid,cid,run.stage_job_id,ApplyRequest(revision=config.revision,review_confirmed=True))
        vacancies.approve(db,vacancies.scoped(db,vid,q.user_id),config,config.revision,q.user_id)
        assert run.status==('processing' if with_rules else 'ready')
        rules=questionnaires.rules(db,cid)
    if with_rules:
        mock(monkeypatch,[{'questions':[{'rule_id':rules[0].rule_id,'question':'Can you accept full-time work?','combination':'all'}],'review_flags':[]}]);assert worker.tick()
        with q.sessions() as db:
            run=db.get(RecruitmentRun,rid);assert run.status=='awaiting_question_review'
            publication=questionnaires.store.by_job(db,run.stage_job_id)
            auth=SimpleNamespace(user=job_store.user(db,q.user_id),roles=frozenset({'hr'}))
            questionnaires.publish(db,auth,vid,cid,publication.id,PublishRequest(review_confirmed=True))
            assert run.status=='ready'
