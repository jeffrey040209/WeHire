import pytest
from sqlalchemy import select,func,text
from sqlalchemy.exc import IntegrityError
from test_auth import harness,ORIGIN
from test_matching_api import setup as matching_setup,enqueue
from test_matching_postgresql import response
from test_vacancies import headers
from app.crud import jobs as job_store,review as store
from app.models import ScreeningResult,ScreeningRecommendation,ScreeningDecision,VacancyAssignment
from app.schemas.matching import MatchingSnapshot
from app.schemas.review import RecommendationSnapshot
from app.services import jobs,review


def setup(h,monkeypatch):
    app,doc,ext,base,head,wid=matching_setup(h,monkeypatch)
    monkeypatch.setattr(review,'get_settings',lambda:h.settings)
    jid=enqueue(h,base,head,ext.id).json()['id'];lease=jobs.claim(h.db,wid);h.db.commit()
    snap=MatchingSnapshot.model_validate(lease.payload)
    assert jobs.complete(h.db,lease,{'output':response(snap),'model_calls':1});h.db.commit()
    row=h.db.scalar(select(ScreeningResult));return app,base,head,wid,row


def test_recommendation_and_human_decision_isolation_history(harness,monkeypatch):
    h=harness;app,base,head,wid,row=setup(h,monkeypatch);url=f'/staff/applications/{app.id}'
    response=h.client.post(url+'/recommendation-jobs',headers={**head,'Idempotency-Key':'review-test-001'},json={'screening_result_id':row.id})
    assert response.status_code==202,response.text
    jid=response.json()['id'];lease=jobs.claim(h.db,wid);h.db.commit();snap=RecommendationSnapshot.model_validate(lease.payload)
    assert snap.eligibility['current']['state']=='unknown'
    result={'output':{'category':'requirement_check','rationale':'Mandatory answers have not been supplied.','strengths':[],'gaps':[],'human_review_required':True},'model_calls':1}
    assert jobs.complete(h.db,lease,result);h.db.commit()
    detail=h.client.get(url+'/review').json();assert detail['category']=='requirement_check'
    rid=detail['recommendation']['id'];payload={'review_context':detail['review_context'],'recommendation_id':rid,'outcome':'shortlist','reason':'Reviewed evidence; arrange human assessment.','confirmed':True}
    assert h.client.post(url+'/decisions',headers={'Origin':ORIGIN,'Idempotency-Key':'decision-test-001'},json=payload).status_code==403
    def decide(key,body):return h.client.post(url+'/decisions',headers={**head,'Idempotency-Key':key},json=body)
    assert decide('stale-review-context',{**payload,'review_context':{**payload['review_context'],'document_id':999}}).status_code==409
    assert decide('decision-test-001',payload).status_code==200
    assert decide('decision-test-001',payload).status_code==200
    assert decide('decision-test-001',{**payload,'outcome':'reject'}).status_code==409
    assert decide('decision-test-002',{**payload,'outcome':'hold'}).status_code==200
    assert h.db.scalar(select(func.count()).select_from(ScreeningDecision))==2
    headers(h,'bob');assert h.client.get(url+'/review').status_code==403
    headers(h,'manager');assert h.client.get(url+'/review').status_code==404
    h.db.add(VacancyAssignment(user_id=h.users['manager'].id,vacancy_id=app.vacancy_id));h.db.commit()
    head=headers(h,'manager');assert h.client.get(url+'/review').status_code==200
    assert h.client.get(f'/staff/vacancies/{app.vacancy_id}/review-queue').json()['counts']['requirement_check']==1
    manager_decision=decide('manager-review-decision',{**payload,'outcome':'hold','reason':'Assigned manager reviewed the evidence.'})
    assert manager_decision.status_code==200,manager_decision.text
    assert manager_decision.json()['decisions'][0]['actor_id']==h.users['manager'].id
    if h.db.bind.dialect.name=='postgresql':
        with pytest.raises(IntegrityError):
            with h.db.begin_nested():h.db.execute(text('UPDATE screening_decisions SET reason=reason'))


def test_changed_eligibility_outdates_recommendation(harness,monkeypatch):
    h=harness;app,base,head,wid,row=setup(h,monkeypatch);auth=type('Auth',(),{'user':h.users['hr']})()
    from app.schemas.review import RecommendationRequest
    jid=review.enqueue(h.db,auth,app.id,RecommendationRequest(screening_result_id=row.id),'outdated-review-key')['id']
    lease=jobs.claim(h.db,wid);h.db.commit()
    assert jobs.complete(h.db,lease,{'output':{'category':'requirement_check','rationale':'Requires confirmation','strengths':[],'gaps':[],'human_review_required':True},'model_calls':1});h.db.commit()
    original=review.eligibility_context
    def changed(db,app_id,user_id):return {**original(db,app_id,user_id),'submission_id':123}
    monkeypatch.setattr(review,'eligibility_context',changed)
    detail=review.view(h.db,auth,app.id)
    assert detail['outdated'] and detail['category']=='processing_issue'
    assert detail['eligibility']['current']['state']=='unknown'
    assert h.client.post(f'/staff/applications/{app.id}/decisions',headers={**head,'Idempotency-Key':'outdated-decision'},json={'review_context':detail['review_context'],'recommendation_id':detail['recommendation']['id'],'outcome':'hold','reason':'Cannot use stale recommendation','confirmed':True}).status_code==409
