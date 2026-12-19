import pytest
from sqlalchemy import select,func,text
from sqlalchemy.exc import IntegrityError
from test_auth import harness,ORIGIN
from test_matching_api import setup as matching_setup,enqueue
from test_matching_postgresql import response
from test_vacancies import headers
from app.crud import application_overview
from app.crud import jobs as job_store,review as store
from app.models import ScreeningResult,ScreeningRecommendation,ScreeningDecision,VacancyAssignment
from app.schemas.matching import MatchingSnapshot
from app.schemas.review import RecommendationSnapshot
from app.services import jobs,review
from app.schemas.review import RecommendationRequest
from app.models import ScreeningValidation
from app.schemas.quality import QualitySnapshot
from app.services import quality


def setup(h,monkeypatch):
    app,doc,ext,base,head,wid=matching_setup(h,monkeypatch)
    monkeypatch.setattr(review,'get_settings',lambda:h.settings)
    jid=enqueue(h,base,head,ext.id).json()['id'];lease=jobs.claim(h.db,wid);h.db.commit();assert lease.job_id==jid
    snap=MatchingSnapshot.model_validate(lease.payload)
    assert jobs.complete(h.db,lease,{'output':response(snap),'model_calls':1});h.db.commit()
    row=h.db.scalar(select(ScreeningResult));return app,base,head,wid,row


def test_screening_status_during_queue_run_and_retry(harness,monkeypatch):
    h=harness;app,doc,ext,base,head,wid=matching_setup(h,monkeypatch)
    detail_url=f'/staff/applications/{app.id}/review'
    queue_url=f'/staff/vacancies/{app.vacancy_id}/review-queue'
    pending=application_overview.SCREENING_IN_PROGRESS

    def assert_category(expected):
        assert h.client.get(detail_url).json()['category']==expected
        queue=h.client.get(queue_url).json()
        assert queue['items'][0]['category']==expected
        assert queue['counts'][expected]==1
        assert queue['counts']['processing_issue']==int(expected=='processing_issue')
        assert application_overview.for_application(h.db,app.id)['recommendation']==expected
        for category in (pending, 'processing_issue'):
            filtered=application_overview.statement(category,'all').with_only_columns(application_overview.Application.id)
            assert (app.id in h.db.scalars(filtered).all())==(category==expected)

    queued=enqueue(h,base,head,ext.id)
    assert queued.status_code==202,queued.text
    assert_category(pending)
    lease=jobs.claim(h.db,wid);h.db.commit()
    assert lease.job_id==queued.json()['id']
    assert_category(pending)
    assert jobs.fail(h.db,lease,'provider_temporary');h.db.commit()
    assert job_store.get(h.db,lease.job_id).status=='queued'
    assert_category(pending)
    assert jobs.cancel(h.db,job_store.get(h.db,lease.job_id));h.db.commit()
    assert_category('processing_issue')


def test_recommendation_and_human_decision_isolation_history(harness,monkeypatch):
    h=harness;app,base,head,wid,row=setup(h,monkeypatch);url=f'/staff/applications/{app.id}'
    response=h.client.post(url+'/recommendation-jobs',headers={**head,'Idempotency-Key':'review-test-001'},json={'screening_result_id':row.id})
    assert response.status_code==202,response.text
    jid=response.json()['id'];lease=jobs.claim(h.db,wid);h.db.commit();snap=RecommendationSnapshot.model_validate(lease.payload)
    assert snap.eligibility['current']['state']=='unknown'
    result={'output':{'category':'requirement_check','rationale':'Mandatory answers have not been supplied.','strengths':[],'gaps':[],'human_review_required':True},'model_calls':1}
    assert jobs.complete(h.db,lease,result);h.db.commit()
    detail=h.client.get(url+'/review').json();assert detail['category']=='requirement_check'
    rid=detail['recommendation']['id'];payload={'review_context':detail['review_context'],'recommendation_id':rid,'outcome':'shortlist','remark':'Reviewed evidence; arrange human assessment.','confirmed':True}
    assert h.client.post(url+'/decisions',headers={'Origin':ORIGIN,'Idempotency-Key':'decision-test-001'},json=payload).status_code==403
    def decide(key,body):return h.client.post(url+'/decisions',headers={**head,'Idempotency-Key':key},json=body)
    assert decide('stale-review-context',{**payload,'review_context':{**payload['review_context'],'document_id':999}}).status_code==409
    assert decide('decision-test-001',payload).status_code==200
    assert decide('decision-test-001',payload).status_code==200
    assert decide('decision-test-001',{**payload,'outcome':'reject'}).status_code==409
    assert decide('decision-test-002',{**payload,'outcome':'hold'}).status_code==200
    assert h.db.scalar(select(func.count()).select_from(ScreeningDecision))==2
    for key, change in [('decision-no-remark', {}), ('decision-null-remark', {'remark': None}),
                        ('decision-blank-remark', {'remark': '   '})]:
        body = {k:v for k,v in payload.items() if k != 'remark'}
        saved = decide(key, {**body, **change})
        assert saved.status_code == 200, saved.text
        assert saved.json()['decisions'][0]['remark'] is None
        assert 'reason' not in saved.json()['decisions'][0]
        assert decide(key, {**body, **change}).status_code == 200
    assert decide('decision-long-remark', {**payload, 'remark':'x'*4001}).status_code == 422
    assert decide('decision-unconfirmed', {**payload, 'confirmed':False}).status_code == 422
    # Old receipts retain their original request JSON after the forward column rename.
    legacy_request = {**{k:v for k,v in payload.items() if k != 'remark'}, 'reason':'Historical staff reason'}
    store.add_decision(h.db, application_id=app.id, recommendation_id=rid, actor_id=h.users['hr'].id,
        outcome='shortlist', remark='Historical staff reason', idempotency_key='legacy-decision-replay',
        request_data=legacy_request)
    h.db.commit()
    count = h.db.scalar(select(func.count()).select_from(ScreeningDecision))
    replay = decide('legacy-decision-replay', {**payload, 'remark':'Historical staff reason'})
    assert replay.status_code == 200, replay.text
    assert h.db.scalar(select(func.count()).select_from(ScreeningDecision)) == count
    assert replay.json()['decisions'][0]['remark'] == 'Historical staff reason'
    assert decide('legacy-decision-replay', {**payload, 'remark':'Different note'}).status_code == 409


    headers(h,'bob');assert h.client.get(url+'/review').status_code==403
    headers(h,'manager');assert h.client.get(url+'/review').status_code==404
    h.db.add(VacancyAssignment(user_id=h.users['manager'].id,vacancy_id=app.vacancy_id));h.db.commit()
    head=headers(h,'manager');assert h.client.get(url+'/review').status_code==200
    assert h.client.get(f'/staff/vacancies/{app.vacancy_id}/review-queue').json()['counts']['requirement_check']==1
    manager_decision=decide('manager-review-decision',{**payload,'outcome':'hold','remark':'Assigned manager reviewed the evidence.'})
    assert manager_decision.status_code==200,manager_decision.text
    assert manager_decision.json()['decisions'][0]['actor_id']==h.users['manager'].id
    if h.db.bind.dialect.name=='postgresql':
        with pytest.raises(IntegrityError):
            with h.db.begin_nested():h.db.execute(text('UPDATE screening_decisions SET remark=remark'))


def test_changed_eligibility_outdates_recommendation(harness,monkeypatch):
    h=harness;app,base,head,wid,row=setup(h,monkeypatch);auth=type('Auth',(),{'user':h.users['hr']})()
    jid=review.enqueue(h.db,auth,app.id,RecommendationRequest(screening_result_id=row.id),'outdated-review-key')['id']
    lease=jobs.claim(h.db,wid);h.db.commit()
    assert jobs.complete(h.db,lease,{'output':{'category':'requirement_check','rationale':'Requires confirmation','strengths':[],'gaps':[],'human_review_required':True},'model_calls':1});h.db.commit()
    original=review.eligibility_context
    def changed(db,app_id,user_id):return {**original(db,app_id,user_id),'submission_id':123}
    monkeypatch.setattr(review,'eligibility_context',changed)
    detail=review.view(h.db,auth,app.id)
    assert detail['outdated'] and detail['category']=='processing_issue'
    assert detail['eligibility']['current']['state']=='unknown'
    assert h.client.post(f'/staff/applications/{app.id}/decisions',headers={**head,'Idempotency-Key':'outdated-decision'},json={'review_context':detail['review_context'],'recommendation_id':detail['recommendation']['id'],'outcome':'hold','remark':'Cannot use stale recommendation','confirmed':True}).status_code==409


def test_quality_validation_job_flags_issues_without_rerun(harness,monkeypatch):
    h=harness;app,base,head,wid,row=setup(h,monkeypatch);url=f'/staff/applications/{app.id}'
    monkeypatch.setattr(quality,'get_settings',lambda:h.settings)
    assert h.client.post(url+'/recommendation-jobs',headers={**head,'Idempotency-Key':'review-quality-001'},json={'screening_result_id':row.id}).status_code==202
    lease=jobs.claim(h.db,wid);h.db.commit()
    assert jobs.complete(h.db,lease,{'output':{'category':'requirement_check','rationale':'Mandatory answers are missing.','strengths':[],'gaps':[],'human_review_required':True},'model_calls':1});h.db.commit()
    rid=h.client.get(url+'/review').json()['recommendation']['id']
    def post(key,body):return h.client.post(url+'/quality-jobs',headers={**head,'Idempotency-Key':key},json=body)
    assert post('quality-missing-001',{'recommendation_id':999}).status_code==404
    queued=post('quality-test-001',{'recommendation_id':rid});assert queued.status_code==202,queued.text
    assert post('quality-test-001',{'recommendation_id':rid}).json()['id']==queued.json()['id']
    lease=jobs.claim(h.db,wid);h.db.commit();snap=QualitySnapshot.model_validate(lease.payload)
    assert snap.recommendation_id==rid and snap.round==0 and not snap.allow_rerun and snap.checks==[]
    criterion=snap.criteria[0].criterion_id
    issue={'kind':'rating_inconsistency','severity':'critical','criterion_id':criterion,'summary':'Internship work was rated at the senior anchor.','citations':[]}
    assert jobs.complete(h.db,lease,{'output':{'issues':[issue]},'model_calls':1});h.db.commit()
    saved=h.db.scalar(select(ScreeningValidation))
    assert saved.verdict=='manual_review' and saved.rerun_target is None and saved.round==0
    detail=h.client.get(url+'/review').json()
    assert detail['quality']['verdict']=='manual_review' and detail['quality']['issues'][0]['criterion_id']==criterion
    assert detail['quality_jobs'][0]['task_type']=='resume.validate'
    with pytest.raises(ValueError):saved.verdict='passed';h.db.flush()
    h.db.rollback()


def test_answer_contradiction_reads_as_requirement_check_on_every_list(harness,monkeypatch):
    """The dashboard, admin and assistant filters must show the same category as the review page."""
    from test_vacancies import publish_questions
    from test_eligibility_api import candidate_headers,body,send
    from app.crud import application_overview as overview
    h=harness;app,base,head,wid,row=setup(h,monkeypatch);url=f'/staff/applications/{app.id}'
    monkeypatch.setattr(quality,'get_settings',lambda:h.settings)
    publish_questions(h.db,app.vacancy_id,row.configuration_id,h.users['hr'].id)
    bob=candidate_headers(h);assert send(h,app.id,bob,body(h,app.id)).status_code==200
    head=headers(h)
    def listed(category):return app.id in h.db.scalars(overview.statement(category,'all',overview.contradicted_applications(h.db)).with_only_columns(overview.Application.id)).all()
    assert h.client.post(url+'/recommendation-jobs',headers={**head,'Idempotency-Key':'review-contradiction-001'},json={'screening_result_id':row.id}).status_code==202
    lease=jobs.claim(h.db,wid);h.db.commit();assert lease.task_type=='resume.recommend'
    assert jobs.complete(h.db,lease,{'output':{'category':'standard_review','rationale':'Supported rubric findings require staff review.','strengths':[],'gaps':[],'human_review_required':True},'model_calls':1});h.db.commit()
    detail=h.client.get(url+'/review').json()
    assert detail['eligibility']['current']['state']=='met' and detail['category']=='standard_review'
    assert overview.for_application(h.db,app.id)['recommendation']=='standard_review' and listed('standard_review')
    queued=h.client.post(url+'/quality-jobs',headers={**head,'Idempotency-Key':'quality-contradiction-001'},json={'recommendation_id':detail['recommendation']['id']})
    assert queued.status_code==202,queued.text
    lease=jobs.claim(h.db,wid);h.db.commit();snap=QualitySnapshot.model_validate(lease.payload)
    rule=snap.eligibility['current']['rules'][0]['rule_id']
    cite={'evidence_id':snap.evidence[0].evidence_id,'source_id':snap.sources[0].source_id,'quote':'Python developer'}
    issue={'kind':'answer_contradiction','severity':'critical','rule_id':rule,'summary':'The resume does not show the required certification.','citations':[cite]}
    assert jobs.complete(h.db,lease,{'output':{'issues':[issue]},'model_calls':1});h.db.commit()
    assert h.client.get(url+'/review').json()['category']=='requirement_check'
    assert overview.contradicted_applications(h.db)=={app.id} and overview.contradicted_applications(h.db,[app.id+1000])==set()
    assert overview.for_application(h.db,app.id)['recommendation']=='requirement_check'
    assert listed('requirement_check') and not listed('standard_review')
    counts=h.client.get(f'/staff/vacancies/{app.vacancy_id}/review-queue').json()['counts']
    assert counts['requirement_check']==1 and counts['standard_review']==0


def test_manual_recommendation_joins_the_screening_run_and_advances_it(harness,monkeypatch):
    from pydantic import SecretStr
    from app.models import RecruitmentRun,ProcessingJob
    from app.services import recruitment_pipeline as pipeline
    h=harness;app,base,head,wid,row=setup(h,monkeypatch);url=f'/staff/applications/{app.id}'
    h.settings.recruitment_automation_enabled=True;h.settings.llm_api_key=SecretStr('synthetic-key')
    for module in (pipeline,quality):monkeypatch.setattr(module,'get_settings',lambda:h.settings)
    response=h.client.post(url+'/recommendation-jobs',headers={**head,'Idempotency-Key':'review-linked-001'},json={'screening_result_id':row.id})
    assert response.status_code==202,response.text
    jid=response.json()['id']
    run=h.db.scalar(select(RecruitmentRun).where(RecruitmentRun.application_id==app.id))
    assert run.kind=='screening' and run.stage_job_id==jid and run.state['screening_result_id']==row.id
    # While it is queued, a second manual request for the same run is refused rather than duplicated.
    again=h.client.post(url+'/recommendation-jobs',headers={**head,'Idempotency-Key':'review-linked-002'},json={'screening_result_id':row.id})
    assert again.status_code in {202,409} and (again.status_code==409 or again.json()['id']==jid)
    lease=jobs.claim(h.db,wid);h.db.commit();assert lease.job_id==jid
    result={'output':{'category':'requirement_check','rationale':'Mandatory answers have not been supplied.','strengths':[],'gaps':[],'human_review_required':True},'model_calls':1}
    assert jobs.complete(h.db,lease,result);h.db.commit()
    h.db.refresh(run)
    assert h.db.get(ProcessingJob,run.stage_job_id).task_type=='resume.validate' and run.status=='processing'


def test_retry_continues_from_a_later_successful_stage(monkeypatch):
    from types import SimpleNamespace
    from app.services import recruitment_pipeline as pipeline
    run=SimpleNamespace(kind='screening',application_id=67,document_id=60,stage_job_id=604)
    failed=SimpleNamespace(id=604,task_type='resume.recommend')
    monkeypatch.setattr(pipeline._persistence,'newer_succeeded',lambda db,a,t,i:SimpleNamespace(id=608,payload={'document_id':60}))
    monkeypatch.setattr(pipeline._persistence,'assign_value',lambda obj,path,value:setattr(obj,path[0],value))
    assert pipeline.adopt_completed(None,run,failed) and run.stage_job_id==608
    run.stage_job_id=604
    monkeypatch.setattr(pipeline._persistence,'newer_succeeded',lambda db,a,t,i:SimpleNamespace(id=609,payload={'document_id':61}))
    assert not pipeline.adopt_completed(None,run,failed) and run.stage_job_id==604
    assert not pipeline.adopt_completed(None,SimpleNamespace(kind='vacancy',application_id=None),failed)
