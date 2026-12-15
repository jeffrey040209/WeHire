"""Real PostgreSQL jobs/budgets with mocked search and model responses only."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from types import SimpleNamespace
import pytest
from pydantic import SecretStr
from sqlalchemy import select, func
from test_jobs_postgresql import queue  # noqa: F401
from test_admin_concurrency import isolated_admin_engine  # noqa: F401
from test_drafting_postgresql import setup as draft_setup, auth
from test_salary import source_rows, interpretation, tool_plan
from app.services import salary, jobs
from app.crud import salary as store, jobs as job_store, vacancies as vacancy_store
from app.schemas.salary import ResearchRequest, ResearchReview
from app.models.salary import ResearchToolBudget, ResearchToolCall, SalaryResearch, SalaryReview
from app.models import JobResult, LLMCall
from app.tools.tavily_search import TavilySearch
from app.agents.model_client import AlibabaProvider, ProviderError
from app.workers.process_jobs import Worker


def prepare(q,monkeypatch):
    vid,cid,rev=draft_setup(q,monkeypatch)
    q.settings.tavily_api_key=SecretStr('synthetic');q.settings.llm_api_key=SecretStr('synthetic')
    monkeypatch.setattr(salary,'get_settings',lambda:q.settings)
    calls=[]
    def search(self,query,context):
        # No SQL transaction/session is held across the external tool request.
        calls.append(query)
        row=source_rows()[1 if 'survey' in query else 0]
        return {'results':[{'url':row.url,'title':row.title,'content':row.excerpt}], 'usage':{'credits':1},'request_id':'safe-test-request'}
    monkeypatch.setattr(TavilySearch,'search',search)
    monkeypatch.setattr(AlibabaProvider,'request_tools',lambda self,snapshot,*args:tool_plan(snapshot))
    monkeypatch.setattr(AlibabaProvider,'generate',lambda self,*args:interpretation().model_dump_json())
    return vid,cid,rev,calls


def enqueue(q,vid,cid,rev,key='salary-test-001',**values):
    with q.sessions() as db:
        return salary.enqueue(db,auth(q,db),vid,cid,ResearchRequest(revision=rev,experience_min=0,experience_max=2,
            public_search_confirmed=True,**values),key)['id']


def work(q):
    worker=Worker(sessions=q.sessions);worker.register()
    assert worker.tick()


def test_complete_research_review_and_apply_preserves_role_and_scorecard(queue,monkeypatch):
    q=queue;vid,cid,rev,calls=prepare(q,monkeypatch)
    with q.sessions() as db:
        config=vacancy_store.configuration(db,vid,cid)
        config.salary_min=4600;config.salary_max=6400;config.salary_currency='MYR';config.salary_period='month'
        db.commit()
    identifier=enqueue(q,vid,cid,rev)
    assert enqueue(q,vid,cid,rev)==identifier
    work(q)
    with q.sessions() as db:
        _,config,job=salary.record(db,auth(q,db),vid,cid,identifier)
        assert job.status=='succeeded',job.failure_code
        value=salary.view(db,auth(q,db),job,config)
        assert len(calls)==2 and len(value['tool_calls'])==2
        assert value['result']['calculation']['minimum']==4700
        assert value['result']['calculation']['internal_band_conflict']
        assert len(value['llm_calls'])==2
        assert value['llm_calls'][0]['call_purpose']=='tool_selection'
        assert db.scalar(select(func.count()).select_from(SalaryResearch))==1
        with pytest.raises(jobs.JobError):
            salary.review(db,auth(q,db),vid,cid,identifier,ResearchReview(revision=rev,action='apply',reason='Reviewed',review_confirmed=True))
        before={key:getattr(config,key) for key in ('title','jd','seniority','employment_type','work_mode','location')}
        salary.review(db,auth(q,db),vid,cid,identifier,ResearchReview(revision=rev,action='apply',review_confirmed=True,acknowledge_band_conflict=True))
        assert (config.salary_min,config.salary_max)==(4700,6800)
        assert all(getattr(config,key)==value for key,value in before.items())
        salary.review(db,auth(q,db),vid,cid,identifier,ResearchReview(revision=rev,action='apply',reason='Replay',review_confirmed=True,acknowledge_band_conflict=True))
        assert db.scalar(select(func.count()).select_from(SalaryReview))==1
        assert all(row.reason == '' for row in db.scalars(select(SalaryReview)))


def test_retry_reuses_committed_search_results_and_caps_local_budget(queue,monkeypatch):
    q=queue;vid,cid,rev,calls=prepare(q,monkeypatch)
    responses=iter([ProviderError('provider_temporary',retry=True),interpretation().model_dump_json()])
    def respond(*args):
        result=next(responses)
        if isinstance(result,Exception):raise result
        return result
    monkeypatch.setattr(AlibabaProvider,'generate',respond)
    identifier=enqueue(q,vid,cid,rev);work(q)
    with q.sessions() as db:
        job=job_store.get(db,identifier);assert job.status=='queued'
        job.available_at=job_store.clock(db)-timedelta(seconds=1);db.commit()
    work(q)
    with q.sessions() as db:
        assert job_store.get(db,identifier).status=='succeeded'
        assert len(calls)==2 and db.scalar(select(func.sum(ResearchToolBudget.reserved)))==2
        assert db.scalar(select(func.count()).select_from(ResearchToolCall))==2
        assert db.scalar(select(func.count()).select_from(LLMCall))==4
        assert db.scalar(select(func.count()).select_from(JobResult))==1


def test_search_titles_with_surrounding_whitespace_complete(queue,monkeypatch):
    # Regression: PublicSource strips whitespace; the provenance check must compare like with like.
    q=queue;vid,cid,rev,calls=prepare(q,monkeypatch)
    def search(self,query,context):
        calls.append(query)
        row=source_rows()[1 if 'survey' in query else 0]
        return {'results':[{'url':row.url,'title':f'  {row.title} \n','content':f'\n{row.excerpt}  '}],'usage':{'credits':1}}
    monkeypatch.setattr(TavilySearch,'search',search)
    identifier=enqueue(q,vid,cid,rev);work(q)
    with q.sessions() as db:
        job=job_store.get(db,identifier)
        assert job.status=='succeeded',job.failure_code
        stored=[row for call in store.calls(db,identifier) for row in call.data['sources']]
        assert all(row['title']==row['title'].strip() and row['excerpt']==row['excerpt'].strip() for row in stored)


def test_finish_accepts_legacy_unstripped_search_rows(queue,monkeypatch):
    # Rows stored before search fields were stripped must still match the agent's normalised sources.
    q=queue;vid,cid,rev,calls=prepare(q,monkeypatch)
    from app.tools import tavily_search
    original=tavily_search.sources
    monkeypatch.setattr(salary,'sources',lambda data,timestamp:[{**row,'title':f' {row["title"]}  '} for row in original(data,timestamp)])
    identifier=enqueue(q,vid,cid,rev);work(q)
    with q.sessions() as db:
        assert job_store.get(db,identifier).status=='succeeded'


def test_failures_persist_value_free_diagnostics_for_calls_and_attempts(queue,monkeypatch):
    # Every failed attempt keeps a diagnostic on its audit event; failed model calls say which check failed.
    from app.models import AuditEvent
    q=queue;vid,cid,rev,calls=prepare(q,monkeypatch)
    def respond(*args):raise ProviderError('invalid_model_output',detail='unexpected_tool_call')
    monkeypatch.setattr(AlibabaProvider,'generate',respond)
    identifier=enqueue(q,vid,cid,rev);work(q)
    with q.sessions() as db:
        assert job_store.get(db,identifier).status=='failed'
        call=db.scalars(select(LLMCall).where(LLMCall.job_id==identifier,LLMCall.call_purpose=='generation')).one()
        assert call.error_detail['detail']=='unexpected_tool_call'
        assert call.error_detail['frames'] and all(frame['file'].startswith('app/') for frame in call.error_detail['frames'])
        event=db.scalars(select(AuditEvent).where(AuditEvent.job_id==identifier,AuditEvent.action=='job.failed')).one()
        assert event.diagnostic['failure_code']=='invalid_model_output' and event.diagnostic['caused_by']['detail']=='unexpected_tool_call'
        value=salary.view(db,auth(q,db),job_store.get(db,identifier),vacancy_store.configuration(db,vid,cid))
        assert value['llm_calls'][-1]['failure_reason']=='unexpected_tool_call'


def test_unexpected_completion_errors_are_kept_per_attempt(queue,monkeypatch):
    from app.models import AuditEvent
    q=queue;vid,cid,rev,calls=prepare(q,monkeypatch)
    def finish(db,job,raw):raise ValueError('Salary source changed')
    monkeypatch.setattr(salary,'finish',finish)
    identifier=enqueue(q,vid,cid,rev);work(q)
    with q.sessions() as db:
        event=db.scalars(select(AuditEvent).where(AuditEvent.job_id==identifier,AuditEvent.action.in_(['job.retry_scheduled','job.failed']))).first()
        assert event.diagnostic['failure_code']=='execution_failed' and event.diagnostic['reason_code']=='salary_source_changed'
        assert event.diagnostic['exception_type']=='ValueError' and event.diagnostic['frames']


def test_budget_exhaustion_makes_no_search_call(queue,monkeypatch):
    q=queue;vid,cid,rev,calls=prepare(q,monkeypatch);q.settings.tavily_monthly_search_limit=0
    identifier=enqueue(q,vid,cid,rev);work(q)
    with q.sessions() as db:
        job=job_store.get(db,identifier)
        assert job.status=='failed' and job.failure_code=='research_budget'
        assert calls==[] and store.research(db,identifier) is None


def test_no_results_and_stale_configuration_cannot_be_applied(queue,monkeypatch):
    q=queue;vid,cid,rev,calls=prepare(q,monkeypatch)
    monkeypatch.setattr(TavilySearch,'search',lambda *args:{'results':[]})
    identifier=enqueue(q,vid,cid,rev);work(q)
    with q.sessions() as db:
        _,config,job=salary.record(db,auth(q,db),vid,cid,identifier)
        assert job.status=='succeeded' and job_store.result(db,identifier).data['calculation']['minimum'] is None
        assert db.scalar(select(func.count()).select_from(LLMCall))==1
        with pytest.raises(jobs.JobError):salary.review(db,auth(q,db),vid,cid,identifier,ResearchReview(revision=rev,action='apply',reason='Check',review_confirmed=True))
        config.revision+=1;db.commit()
        assert not salary.view(db,auth(q,db),job,config)['stale']
        config.location='Different city';db.commit()
        assert salary.view(db,auth(q,db),job,config)['stale_reasons']==['location']


def test_concurrent_reservations_do_not_exceed_cap(queue,monkeypatch):
    q=queue;vid,cid,rev,_=prepare(q,monkeypatch);identifier=enqueue(q,vid,cid,rev)
    def reserve(number):
        with q.sessions() as db:
            row=store.reserve(db,'2026-12',1,job_id=identifier,attempt=1,search_number=number,tool='tavily_basic_search',query='Public salary',status='started')
            db.commit();return row is not None
    with ThreadPoolExecutor(max_workers=2) as pool:assert sum(pool.map(reserve,[1,2]))==1
