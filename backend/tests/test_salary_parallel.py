"""Salary/scorecard isolation and freshness; synthetic models only."""
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import select, func
from test_jobs_postgresql import queue  # noqa: F401
from test_admin_concurrency import isolated_admin_engine  # noqa: F401
from test_salary_postgresql import prepare, enqueue, work
from test_drafting_postgresql import auth
from test_scorecards import output
from test_salary import snapshot
from app.agents import scorecard_drafting
from app.crud import vacancies as vacancy_store, jobs as job_store, pipeline as run_store
from app.models import ProcessingJob, RecruitmentRun, LLMCall
from app.schemas.scorecard import GenerationRequest, ApplyRequest
from app.schemas.salary import ResearchReview, ResearchRequest
from app.services import salary, scorecards, recruitment_pipeline as pipeline, jobs, vacancies


def config_for(snap):
    return SimpleNamespace(**snap.role, revision=99, salary_min=None, salary_max=None,
        salary_currency=None, salary_period=None)


def test_research_freshness_uses_actual_inputs_not_scorecard_revision():
    snap=snapshot();config=config_for(snap)
    assert salary.current(config,snap)
    config.location='Different city'
    assert salary.changed_inputs(config,snap)==['location']
    config.location=snap.role['location'];config.salary_min=4000;config.salary_max=7000
    config.salary_currency='MYR';config.salary_period='month'
    assert salary.changed_inputs(config,snap)==['salary_reference']


@pytest.mark.parametrize('first', ['salary','scorecard'])
@pytest.mark.parametrize('apply_first', ['salary','scorecard'])
def test_parallel_jobs_finish_and_apply_independently(queue, monkeypatch, first, apply_first):
    q=queue;vid,cid,rev,_=prepare(q,monkeypatch)
    monkeypatch.setattr(pipeline,'enabled',lambda:True)
    monkeypatch.setattr(scorecards,'get_settings',lambda:q.settings)
    monkeypatch.setattr(scorecard_drafting.AlibabaProvider,'generate',lambda *args:json.dumps(output()))
    with q.sessions() as db:
        vacancy=vacancies.scoped(db,vid,q.user_id);config=vacancy_store.configuration(db,vid,cid)
        if first=='scorecard':pipeline.on_brief(db,vacancy,config,q.user_id);db.commit()
    salary_id=enqueue(q,vid,cid,rev)
    with q.sessions() as db:
        if first=='salary':
            scorecard_id=scorecards.enqueue(db,auth(q,db),vid,cid,GenerationRequest(revision=rev),'parallel-scorecard')['id']
        else:scorecard_id=scorecards.store.active(db,vid,cid).id
        with pytest.raises(jobs.JobError):
            salary.enqueue(db,auth(q,db),vid,cid,ResearchRequest(revision=rev,experience_min=0,experience_max=2,public_search_confirmed=True),'duplicate-salary')
        with pytest.raises(jobs.JobError):
            scorecards.enqueue(db,auth(q,db),vid,cid,GenerationRequest(revision=rev),'duplicate-scorecard')
        assert salary_id!=scorecard_id
        assert db.scalar(select(func.count()).select_from(ProcessingJob))==2
        salary_run=run_store.by_scope(db,f'auxiliary:{salary_id}')
        assert salary_run.stage_job_id==salary_id
        before=salary_run.state.copy()
        pipeline.on_job(db,job_store.get(db,scorecard_id));db.commit()
        assert salary_run.stage_job_id==salary_id and salary_run.state==before
        if first=='scorecard':assert run_store.by_scope(db,f'vacancy:{cid}').stage_job_id==scorecard_id
    work(q);work(q)
    with q.sessions() as db:
        assert all(job_store.get(db,j).status=='succeeded' for j in (salary_id,scorecard_id))
        assert db.scalar(select(func.count()).select_from(LLMCall))==3
        for kind in (apply_first,'scorecard' if apply_first=='salary' else 'salary'):
            config=vacancy_store.configuration(db,vid,cid)
            if kind=='salary':
                assert not salary.view(db,auth(q,db),job_store.get(db,salary_id),config)['stale']
                salary.review(db,auth(q,db),vid,cid,salary_id,ResearchReview(revision=config.revision,action='apply',review_confirmed=True))
            else:
                assert scorecards.current(db,job_store.get(db,scorecard_id))
                scorecards.apply(db,auth(q,db),vid,cid,scorecard_id,ApplyRequest(revision=config.revision,review_confirmed=True))
        assert len(vacancy_store.criteria(db,cid))==2
        assert (config.salary_min,config.salary_max)==(4700,6800)


def test_concurrent_different_keys_create_only_one_salary_job(queue,monkeypatch):
    q=queue;vid,cid,rev,_=prepare(q,monkeypatch)
    def submit(i):
        try:return enqueue(q,vid,cid,rev,key=f'concurrent-salary-{i}')
        except jobs.JobError as error:return error.status
    with ThreadPoolExecutor(max_workers=2) as pool:values=list(pool.map(submit,range(2)))
    assert 409 in values
    with q.sessions() as db:assert db.scalar(select(func.count()).select_from(ProcessingJob))==1


@pytest.mark.parametrize('field', ['title','seniority','location','employment_type','work_mode','min_experience_years'])
def test_relevant_research_changes_are_named(field):
    snap=snapshot(role={**snapshot().role,'min_experience_years':1});config=config_for(snap)
    setattr(config,field,2 if field=='min_experience_years' else 'changed')
    assert salary.changed_inputs(config,snap)==[field]


def test_salary_expiry_is_exposed_without_revision_change(monkeypatch):
    snap=snapshot();config=config_for(snap)
    monkeypatch.setattr(salary.jobs,'status',lambda *args:{})
    monkeypatch.setattr(salary.store,'research',lambda *args:None)
    monkeypatch.setattr(salary.store,'calls',lambda *args:[])
    monkeypatch.setattr(salary.job_store,'clock',lambda *args:datetime(2027,1,20,tzinfo=timezone.utc))
    monkeypatch.setattr(salary,'get_settings',lambda:SimpleNamespace(salary_research_fresh_days=30))
    job=SimpleNamespace(id=1,payload=snap.model_dump(mode='json'))
    assert salary.view(None,None,job,config)['stale_reasons']==['expired']


def test_relevant_change_blocks_salary_apply(queue,monkeypatch):
    q=queue;vid,cid,rev,_=prepare(q,monkeypatch);identifier=enqueue(q,vid,cid,rev);work(q)
    with q.sessions() as db:
        config=vacancy_store.configuration(db,vid,cid);config.location='Different city';config.revision+=1;db.commit()
        with pytest.raises(jobs.JobError,match='inputs changed'):
            salary.review(db,auth(q,db),vid,cid,identifier,ResearchReview(revision=config.revision,action='apply',review_confirmed=True))


@pytest.mark.parametrize('expected,updated', [(2,3),(1,1)])
def test_parallel_salary_preserves_plan_job_and_only_advances_current_fence(monkeypatch,expected,updated):
    run=SimpleNamespace(configuration_id=1,stage_job_id=11,state={'options':{'draft_vacancy':False},'expected_revision':expected})
    job=SimpleNamespace(id=10,vacancy_id=1,payload={'configuration_id':1})
    monkeypatch.setattr(pipeline.store,'by_scope',lambda db,key:run if key=='vacancy:1' else None)
    monkeypatch.setattr(pipeline.vacancy_store,'configuration',lambda *args:SimpleNamespace(revision=3))
    pipeline.on_reviewed_stage(None,job,'salary',1,previous_revision=2)
    assert run.stage_job_id==11 and run.state['expected_revision']==updated
