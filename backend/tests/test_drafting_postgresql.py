"""Worker and transactional drafting tests on isolated PostgreSQL; synthetic providers only."""
import json
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
import pytest
from pydantic import SecretStr
from sqlalchemy import select, func, text
from sqlalchemy.exc import IntegrityError
from test_jobs_postgresql import queue  # noqa: F401
from test_admin_concurrency import isolated_admin_engine  # noqa: F401
from test_drafting import proposal
from test_vacancies import brief, seed_scorecard
from app.agents import drafting_common
from app.core.security import role_names
from app.crud import jobs as job_store, drafting as store, vacancies as vacancy_store
from app.models import LLMCall, VacancyAssignment, User
from app.models.drafting import VacancyDraftApplication, InterviewQuestionSet
from app.schemas.vacancy import RoleBriefInput, UpdateRoleBriefInput
from app.schemas.drafting import DraftRequest, ReviewRequest, ApplyVacancyRequest
from app.services import drafting, vacancies, jobs, vacancy_context, recruitment_pipeline
from app.workers.process_jobs import Worker
from test_vacancy_context_postgresql import setup as context_setup, drain, share
from test_library_postgresql import upload
from app.models import Application, RecruitmentRun
from app.services import application_context, scorecards
from test_evidence_postgresql import claim, context
from app.schemas.drafting import DraftSnapshot


def setup(q, monkeypatch, approved=False):
    q.settings.llm_api_key=SecretStr('synthetic-key')
    monkeypatch.setattr(drafting,'get_settings',lambda:q.settings)
    monkeypatch.setattr(vacancy_context,'get_settings',lambda:q.settings)
    monkeypatch.setattr(recruitment_pipeline,'enabled',lambda:False)
    with q.sessions() as db:
        result=vacancies.create(db,RoleBriefInput(**brief()),q.user_id)
        vid=result['id'];cid=result['versions'][0]['id']
        if approved:
            result=seed_scorecard(db,vid,cid,q.user_id)
            config=vacancy_store.configuration(db,vid,cid)
            vacancies.approve(db,vacancies.scoped(db,vid,q.user_id),config,config.revision,q.user_id)
        revision=vacancy_store.configuration(db,vid,cid).revision
    return vid,cid,revision


def auth(q,db):return SimpleNamespace(user=job_store.user(db,q.user_id))


def enqueue(q,vid,cid,rev,kind='vacancy',key='draft-worker-001',**kwargs):
    with q.sessions() as db:
        return drafting.enqueue(db,auth(q,db),vid,cid,kind,
            DraftRequest(revision=rev,short_brief='Build a junior AI chatbot team.',**kwargs),key)['id']


def run(q):
    worker=Worker(sessions=q.sessions);worker.register();assert worker.tick()


def model(monkeypatch,output):
    def generate(self,snapshot,messages,ctx):
        ctx.record_response({'id':'synthetic-request','model':snapshot.model,
            'usage':{'prompt_tokens':20,'completion_tokens':30,'total_tokens':50}})
        return json.dumps(output)
    monkeypatch.setattr(drafting_common.AlibabaProvider,'generate',generate)


def test_vacancy_apply_is_reviewed_and_respects_disabled_automation(queue,monkeypatch):
    q=queue;vid,cid,rev=setup(q,monkeypatch);model(monkeypatch,proposal())
    with ThreadPoolExecutor(max_workers=3) as pool:ids=list(pool.map(lambda _:enqueue(q,vid,cid,rev),range(3)))
    assert len(set(ids))==1
    run(q)
    with q.sessions() as db:
        job=job_store.get(db,ids[0]);assert job.status=='succeeded'
        calls=list(db.scalars(select(LLMCall).where(LLMCall.job_id==job.id)))
        assert len(calls)==1 and calls[0].agent_name=='vacancy_drafting' and calls[0].total_tokens==50
        view=drafting.apply(db,auth(q,db),vid,cid,job.id,ReviewRequest(revision=rev,review_confirmed=True))
        config=next(c for c in view['versions'] if c['id']==cid)
        assert 'About the Role' in config['jd'] and 'Requirements' in config['jd'] and config['criteria']==[]
        assert config['status']=='draft' and db.scalar(select(func.count()).select_from(VacancyDraftApplication))==1
        assert db.scalar(select(func.count()).select_from(job_store.ProcessingJob))==1
        # Replay applies no additional changes even with the original source revision.
        assert drafting.apply(db,auth(q,db),vid,cid,job.id,ReviewRequest(revision=rev,review_confirmed=True))['id']==vid
        with pytest.raises(ValueError):
            with db.begin_nested():
                store.receipt(db,job.id).applied_revision=99
                db.flush()


def test_stale_brief_and_unassigned_access_cannot_apply(queue,monkeypatch):
    q=queue;vid,cid,rev=setup(q,monkeypatch);model(monkeypatch,proposal());identifier=enqueue(q,vid,cid,rev)
    run(q)
    with q.sessions() as db:
        vacancy=vacancies.scoped(db,vid,q.user_id);config=vacancy_store.configuration(db,vid,cid)
        vacancies.save_brief(db,vacancy,config,UpdateRoleBriefInput(**{**brief(),'jd':'Changed role'},revision=rev),actor_id=q.user_id)
        with pytest.raises(jobs.JobError):drafting.apply(db,auth(q,db),vid,cid,identifier,ReviewRequest(revision=config.revision,review_confirmed=True))
        other=User(email='unassigned@example.com',password_hash='synthetic');db.add(other);db.flush()
        with pytest.raises(vacancies.VacancyError):drafting.source(db,other.id,vid,cid,'vacancy')


def test_applied_draft_edited_by_staff_revises_their_saved_wording(queue,monkeypatch):
    q=queue;vid,cid,rev=setup(q,monkeypatch);model(monkeypatch,proposal())
    applied=enqueue(q,vid,cid,rev);run(q)
    stale=enqueue(q,vid,cid,rev,key='draft-worker-002');run(q)
    with q.sessions() as db:
        drafting.apply(db,auth(q,db),vid,cid,applied,ReviewRequest(revision=rev,review_confirmed=True))
        vacancy=vacancies.scoped(db,vid,q.user_id);config=vacancy_store.configuration(db,vid,cid)
        vacancies.save_brief(db,vacancy,config,UpdateRoleBriefInput(**{**brief(),'jd':'Staff edited role'},revision=config.revision),actor_id=q.user_id)
        rev=vacancy_store.configuration(db,vid,cid).revision
    # A proposal that was never applied stays stale once the brief changed.
    with pytest.raises(jobs.JobError):enqueue(q,vid,cid,rev,key='draft-revision-002',parent_job_id=stale,instruction='Add remote work.')
    revised=enqueue(q,vid,cid,rev,key='draft-revision-001',parent_job_id=applied,instruction='Add remote work.')
    with q.sessions() as db:
        job=job_store.get(db,revised);snapshot=DraftSnapshot.model_validate(job.payload)
        assert job.task_type=='vacancy.revise' and snapshot.previous_proposal is None
        assert snapshot.brief.jd=='Staff edited role' and snapshot.instruction=='Add remote work.' and snapshot.source_revision==rev


def test_approved_interview_history_save_revision_and_no_vacancy_edit(queue,monkeypatch):
    q=queue;vid,cid,rev=setup(q,monkeypatch,True)
    question={'question':'How would you debug an API?','topic':'Debugging','purpose':'Explore investigation.',
        'criterion_ids':[],'expected_indicators':['Reproduce the issue.'],'follow_ups':['What would you inspect next?']}
    model(monkeypatch,{'questions':[question],'assumptions':[]})
    identifier=enqueue(q,vid,cid,rev,'interview',question_count=1);run(q)
    with q.sessions() as db:
        assert store.question_set(db,identifier).saved_by is None
        result=drafting.save_interviews(db,auth(q,db),vid,cid,identifier,ReviewRequest(revision=rev,review_confirmed=True))
        assert result['saved'] and vacancy_store.configuration(db,vid,cid).revision==rev
        assert db.scalar(select(func.count()).select_from(InterviewQuestionSet))==1
        # Saved sets cannot have their content rewritten.
        with pytest.raises(ValueError):
            with db.begin_nested():
                store.question_set(db,identifier).data={}
                db.flush()
    revised=enqueue(q,vid,cid,rev,'interview','draft-revision-001',question_count=1,parent_job_id=identifier,instruction='Make it practical.')
    run(q)
    with q.sessions() as db:
        assert store.question_set(db,revised) and store.question_set(db,identifier).saved_by==q.user_id
        assert db.scalar(select(func.count()).select_from(InterviewQuestionSet))==2


def test_invalid_question_output_stops_without_repair_or_saved_set(queue,monkeypatch):
    q=queue;vid,cid,rev=setup(q,monkeypatch,True);model(monkeypatch,{'questions':[],'assumptions':[]})
    identifier=enqueue(q,vid,cid,rev,'interview');run(q)
    with q.sessions() as db:
        assert job_store.get(db,identifier).status=='failed' and store.question_set(db,identifier) is None
        assert db.scalar(select(func.count()).select_from(LLMCall).where(LLMCall.job_id==identifier))==1


def test_migration_installs_history_guards(postgres_engine):
    with postgres_engine.connect() as db:
        names=set(db.scalars(text("SELECT tgname FROM pg_trigger WHERE NOT tgisinternal")))
        assert {'guard_vacancy_draft_receipts','guard_interview_history'} <= names


def test_knowledge_base_sources_citations_sharing_and_replacement(queue,monkeypatch):
    q=queue;_,vid,cid=context_setup(q,monkeypatch)
    q.settings.llm_api_key=SecretStr('synthetic-key')
    monkeypatch.setattr(drafting,'get_settings',lambda:q.settings)
    selected=upload(q)
    drain(q)
    share(q,vid,selected.doc)
    def generate(self,snapshot,messages,ctx):
        content=messages[1]['content']
        passages=json.loads(content.split('Authorised project passages: ',1)[1].split('\nRevision request:',1)[0])
        assert passages and all(p['document_id']==selected.doc for p in passages)
        output=proposal()
        output['citations'] = [{'chunk_id': passages[0]['chunk_id']}] * 2
        return json.dumps(output)
    monkeypatch.setattr(drafting_common.AlibabaProvider,'generate',generate)
    identifier=enqueue(q,vid,cid,1);run(q)
    with q.sessions() as db:
        job=job_store.get(db,identifier)
        assert job.status=='succeeded',job.failure_code
        stored = job_store.result(db,identifier).data
        assert stored['source_references']
        citations = stored['proposal']['citations']
        assert len(citations) == 1
        assert len(citations[0]['quote']) >= 25
        other=User(email='assigned-other@example.com',password_hash='synthetic');db.add(other);db.flush()
        db.add(VacancyAssignment(user_id=other.id,vacancy_id=vid));db.commit()
        # Knowledge Base files are shared with the vacancy, so drafts built from them are too.
        assert jobs.status(db,SimpleNamespace(user=other),identifier)['id']==identifier
    upload(q,key='rag-replacement-001',document_id=selected.doc)
    with q.sessions() as db:
        with pytest.raises(jobs.JobError):drafting.apply(db,auth(q,db),vid,cid,identifier,ReviewRequest(revision=1,review_confirmed=True))


def test_application_interviews_use_pinned_configuration_and_no_candidate_data(queue,monkeypatch):
    q=queue;vid,cid,rev=setup(q,monkeypatch,True)
    with q.sessions() as db:
        person=User(email='candidate-only@example.com',password_hash='synthetic');db.add(person);db.flush()
        application=Application(candidate_user_id=person.id,vacancy_id=vid);db.add(application);db.flush()
        config=vacancy_store.configuration(db,vid,cid)
        application_context.pin(db,application,config,person.id,'self_application');db.commit();aid=application.id
    question={'question':'How would you debug an API?','topic':'Debugging','purpose':'Explore investigation.',
        'criterion_ids':[],'expected_indicators':['Reproduce the issue.'],'follow_ups':[]}
    model(monkeypatch,{'questions':[question],'assumptions':[]})
    identifier=enqueue(q,vid,cid,rev,'interview',question_count=1,application_id=aid)
    run(q)
    with q.sessions() as db:
        assert store.question_set(db,identifier).application_id==aid
        payload=job_store.get(db,identifier).payload
        assert 'candidate-only@example.com' not in json.dumps(payload) and 'candidate_user_id' not in payload
        with pytest.raises(jobs.JobError):drafting.source(db,q.user_id,vid,cid,'interview',application_id=999999)


def test_completion_replay_cannot_duplicate_question_sets(queue,monkeypatch):
    q=queue;vid,cid,rev=setup(q,monkeypatch,True)
    question={'question':'How would you debug an API?','topic':'Debugging','purpose':'Explore investigation.',
        'criterion_ids':[],'expected_indicators':['Reproduce the issue.'],'follow_ups':[]}
    model(monkeypatch,{'questions':[question],'assumptions':[]})
    identifier=enqueue(q,vid,cid,rev,'interview',question_count=1)
    lease=claim(q,identifier)
    result=drafting.process(context(q,lease),DraftSnapshot.model_validate(lease.payload))
    with q.sessions() as db:
        assert jobs.complete(db,lease,result);db.commit()
    with q.sessions() as db:
        assert jobs.complete(db,lease,result) is False
        assert db.scalar(select(func.count()).select_from(InterviewQuestionSet))==1


def test_apply_vacancy_preserves_salary_and_blank_staff_work_mode(queue,monkeypatch):
    q=queue;vid,cid,rev=setup(q,monkeypatch)
    salary={'minimum':4000,'maximum':6000,'currency':'MYR','period':'month'}
    model(monkeypatch,proposal())
    with q.sessions() as db:
        identifier=drafting.enqueue(db,auth(q,db),vid,cid,'vacancy',
            DraftRequest(revision=rev,short_brief='Hybrid junior AI chatbot team.'),'draft-salary-001')['id']
    run(q)
    with q.sessions() as db:
        view=drafting.apply(db,auth(q,db),vid,cid,identifier,ReviewRequest(revision=rev,review_confirmed=True))
        config=next(c for c in view['versions'] if c['id']==cid)
        assert (config['salary_min'],config['salary_max'],config['work_mode'])==(None,None,'')
        assert 'Employment Details' not in config['jd'] and 'Company Information' not in config['jd']


@pytest.mark.parametrize('settings', [
    {'seniority':'junior','location':'Maluri','employment_type':'full_time','work_mode':'on_site'},
    {'seniority':'','location':'','employment_type':'','work_mode':''},
])
def test_apply_legacy_role_details_cannot_fill_or_replace_staff_settings(queue, monkeypatch, settings):
    q=queue;vid,cid,rev=setup(q,monkeypatch)
    with q.sessions() as db:
        config=vacancy_store.configuration(db,vid,cid)
        for key,value in settings.items(): setattr(config,key,value)
        db.commit()
    model(monkeypatch,proposal())
    identifier=enqueue(q,vid,cid,rev)
    run(q)
    with q.sessions() as db:
        # Simulate a historically saved successful proposal carrying model metadata.
        result=job_store.result(db,identifier)
        data={**result.data,'proposal':{**result.data['proposal'],'role_details':{
            'seniority':'senior','location':'Penang','employment_type':'contract','work_mode':'remote'}}}
        # Use the apply boundary with a historical view; do not alter append-only job results.
        original_result=job_store.result
        monkeypatch.setattr(job_store,'result',lambda db,job_id: SimpleNamespace(data=data) if job_id==identifier else original_result(db,job_id))
        if not settings['seniority']:
            # Blank staff settings are never filled from model metadata; the incomplete brief is refused.
            with pytest.raises(jobs.JobError) as refused:
                drafting.apply(db,auth(q,db),vid,cid,identifier,ReviewRequest(revision=rev,review_confirmed=True))
            assert refused.value.status==422 and 'seniority' in refused.value.detail
            db.rollback()
            view=vacancies.vacancy_view(db,vacancies.scoped(db,vid,q.user_id))
        else:
            view=drafting.apply(db,auth(q,db),vid,cid,identifier,ReviewRequest(revision=rev,review_confirmed=True))
        config=next(c for c in view['versions'] if c['id']==cid)
        assert all(config[key]==value for key,value in settings.items())


def test_unsaved_role_context_is_snapshotted_and_applied_atomically(queue, monkeypatch):
    q = queue
    vid, cid, revision = setup(q, monkeypatch)
    model(monkeypatch, proposal())
    unsaved = RoleBriefInput(**{**brief(), "location": "Penang", "work_mode": "hybrid",
        "salary_min": 4000, "salary_max": 6500, "min_cgpa": 3.2})
    identifier = enqueue(q, vid, cid, revision, brief=unsaved)
    with q.sessions() as db:
        config = vacancy_store.configuration(db, vid, cid)
        assert config.location != "Penang"  # Enqueue does not save the form.
        assert config.revision == revision
        assert job_store.get(db, identifier).payload["brief"]["location"] == "Penang"
    run(q)
    with q.sessions() as db:
        # The proposal only fills the form: viewing it saves nothing.
        rendered = drafting.view(db, auth(q, db), job_store.get(db, identifier))["rendered"]
        assert rendered["title"] == proposal()["title"] and proposal()["about_role"] in rendered["jd"]
        assert proposal()["responsibilities"][0] in rendered["responsibilities"]
        assert vacancy_store.configuration(db, vid, cid).revision == revision and store.receipt(db, identifier) is None
    # Staff edit the filled form (settings and AI wording alike), then Save role brief applies exactly that form.
    edited = rendered["responsibilities"] + "\n• Mentor new interns."
    current_form = unsaved.model_copy(update={**rendered, "responsibilities": edited, "location": "Ipoh", "min_experience_years": 2})
    with q.sessions() as db:
        result = drafting.apply(db, auth(q, db), vid, cid, identifier,
            ApplyVacancyRequest(revision=revision, review_confirmed=True, brief=current_form))
        saved = next(item for item in result["versions"] if item["id"] == cid)
        assert saved["location"] == "Ipoh" and saved["work_mode"] == "hybrid"
        assert (saved["salary_min"], saved["salary_max"], saved["min_experience_years"]) == (4000, 6500, 2)
        assert saved["min_cgpa"] == 3.2 and saved["status"] == "draft"
        assert (saved["title"], saved["jd"], saved["responsibilities"]) == (rendered["title"], rendered["jd"], edited)
        assert store.receipt(db, identifier).applied_revision == saved["revision"]


@pytest.mark.parametrize("complete", [True, False])
def test_standalone_apply_and_later_brief_save_automatically_queue_one_scorecard(queue, monkeypatch, complete):
    q = queue
    vid, cid, revision = setup(q, monkeypatch)
    monkeypatch.setattr(recruitment_pipeline, 'enabled', lambda: True)
    monkeypatch.setattr(scorecards, 'get_settings', lambda: q.settings)
    model(monkeypatch, proposal())
    form = RoleBriefInput(**{**brief(), 'location': 'Penang' if complete else ''})
    identifier = enqueue(q, vid, cid, revision, brief=form)
    run(q)
    with q.sessions() as db:
        cards = lambda: list(db.scalars(select(job_store.ProcessingJob).where(job_store.ProcessingJob.task_type == 'scorecard.generate')))
        if not complete:
            # An incomplete brief is refused before anything is saved or prepared.
            with pytest.raises(jobs.JobError) as refused:
                drafting.apply(db, auth(q, db), vid, cid, identifier,
                    ApplyVacancyRequest(revision=revision, review_confirmed=True, brief=form))
            assert refused.value.status == 422 and 'location' in refused.value.detail
            db.rollback()
            assert cards() == [] and vacancy_store.configuration(db, vid, cid).revision == revision
            form = form.model_copy(update={'location': 'Penang'})
        drafting.apply(db, auth(q, db), vid, cid, identifier,
            ApplyVacancyRequest(revision=revision, review_confirmed=True, brief=form))
        assert len(cards()) == 1
        # Applying the same proposal again never queues duplicate preparation.
        drafting.apply(db, auth(q, db), vid, cid, identifier,
            ApplyVacancyRequest(revision=revision, review_confirmed=True, brief=form))
        assert len(cards()) == 1
        preparation = db.scalar(select(RecruitmentRun).where(RecruitmentRun.scope_key == f'vacancy:{cid}'))
        assert preparation.status == 'processing' and preparation.stage_job_id == cards()[0].id
        config = vacancy_store.configuration(db, vid, cid)
        recruitment_pipeline.on_brief(db, vacancies.scoped(db, vid, q.user_id), config, q.user_id)
        db.commit()
        assert len(cards()) == 1 and config.status == 'draft'


def test_stale_proposal_still_saves_the_reviewed_form(queue, monkeypatch):
    q = queue
    vid, cid, revision = setup(q, monkeypatch)
    model(monkeypatch, proposal())
    identifier = enqueue(q, vid, cid, revision)
    run(q)
    # The proposal goes stale after staff placed it in the form (for example, a source document changed).
    monkeypatch.setattr(drafting, 'current', lambda db, job: False)
    form = RoleBriefInput(**{**brief(), 'title': 'Reviewed title', 'responsibilities': 'Edited by staff.'})
    with q.sessions() as db:
        view = drafting.apply(db, auth(q, db), vid, cid, identifier,
            ApplyVacancyRequest(revision=revision, review_confirmed=True, brief=form))
        saved = next(item for item in view['versions'] if item['id'] == cid)
        assert (saved['title'], saved['responsibilities']) == ('Reviewed title', 'Edited by staff.')
        assert saved['revision'] == revision + 1 and store.receipt(db, identifier) is None
        # Callers that do not send the form still cannot apply a stale proposal.
        with pytest.raises(jobs.JobError):
            drafting.apply(db, auth(q, db), vid, cid, identifier, ReviewRequest(revision=saved['revision'], review_confirmed=True))
