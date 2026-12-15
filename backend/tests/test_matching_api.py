"""Matching staff APIs, configuration binding and migrated result guards."""
from types import SimpleNamespace
import pytest
from pydantic import SecretStr
from sqlalchemy import select,func,text
from sqlalchemy.exc import IntegrityError
from test_auth import harness,ORIGIN
from test_documents import setup as document_setup,upload,text_pdf
from test_vacancies import headers,seed_scorecard,approve
from test_matching_postgresql import response
from job_helpers import skip_indexing
from app.crud import jobs as job_store,evidence as evidence_store
from app.models import ScreeningResult,VacancyAssignment,VacancyConfiguration,Application,JobResult,ScreeningCriterion
from app.schemas.matching import MatchingSnapshot
from app.schemas.evidence import ExtractionSnapshot
from app.services import evidence,matching,jobs,vacancies


def setup(h,monkeypatch):
    application,path,head=document_setup(h,monkeypatch)
    uploaded=upload(h,path,head,text_pdf()).json()['document']
    h.settings.llm_api_key=SecretStr('synthetic-key')
    for module in [evidence,matching,jobs]:monkeypatch.setattr(module,'get_settings',lambda:h.settings)
    staff=headers(h)
    auth=SimpleNamespace(user=h.users['hr'],roles=frozenset({'hr'}))
    jid=evidence.enqueue(h.db,auth,application.id,uploaded['id'],'api-evidence-test')['id']
    job=job_store.get(h.db,jid);snap=ExtractionSnapshot.model_validate(job.payload)
    worker=job_store.register_worker(h.db,'matching-api-test');h.db.commit()
    lease=jobs.claim(h.db,worker.id);h.db.commit();assert lease.job_id==jid
    data={**snap.model_dump(include={'document_id','document_version','application_id','configuration_id','source_revision','parser_version','provider','model'}),
        'segments':[{'key':'s000001','location':'pdf/page/1','page':1,'method':'parser','text':'Python developer building APIs.'}],
        'evidence':{'skills':[{'name':'Python','citations':[{'segment_key':'s000001','quote':'Python developer'}]}],'employment':[],'projects':[],'education':[]},'model_calls':1}
    assert jobs.complete(h.db,lease,data);h.db.commit()
    skip_indexing(h.db);h.db.commit()
    extraction=evidence_store.runs(h.db,uploaded['id'])[0]
    return application,uploaded,extraction,f"/staff/applications/{application.id}/resumes/{uploaded['id']}",staff,worker.id


def enqueue(h,base,head,extraction,key='matching-api-key-001'):
    return h.client.post(base+'/matching-jobs',headers={**head,'Idempotency-Key':key},json={'extraction_id':extraction})


def test_matching_staff_api_permissions_and_result_guards(harness,monkeypatch):
    h=harness;app,doc,ext,base,head,wid=setup(h,monkeypatch)
    assert h.client.get(base+'/matching-results').json()=={'jobs':[],'items':[]}
    assert enqueue(h,base,{'Origin':ORIGIN},ext.id).status_code==403
    assert enqueue(h,base,head,999999).status_code==404
    assert h.client.post(base+'/matching-jobs',headers={**head,'Idempotency-Key':'matching-inject-key'},json={'extraction_id':ext.id,'candidate_user_id':h.users['bob'].id}).status_code==422
    queued=enqueue(h,base,head,ext.id);assert queued.status_code==202,queued.text
    jid=queued.json()['id'];assert enqueue(h,base,head,ext.id).json()['id']==jid
    assert enqueue(h,base,head,999999).status_code==409
    lease=jobs.claim(h.db,wid);h.db.commit()
    snap=MatchingSnapshot.model_validate(lease.payload)
    assert set(lease.payload).isdisjoint({'answers','eligibility','disc','prompt_version','schema_version'})
    assert jobs.complete(h.db,lease,{'output':response(snap),'model_calls':1});h.db.commit()
    result=h.client.get(base+f'/matching-jobs/{jid}');assert result.status_code==200,result.text
    assert result.json()['screening_result']['final_total']=='75.00'
    assert h.client.get(base+'/matching-results').json()['items'][0]['configuration_id']==doc['configuration_id']
    assert h.client.get(base+'/matching-jobs/999999').status_code==404
    h.client.cookies.clear();assert h.client.get(base+'/matching-results').status_code==401
    for candidate in ['bob','carol']:
        candidate_head=headers(h,candidate)
        assert h.client.get(base+'/matching-results').status_code==403
        assert enqueue(h,base,candidate_head,ext.id,'candidate-blocked-'+candidate).status_code==403
        assert h.client.get(f'/staff/jobs/{jid}').status_code==403
    manager=headers(h,'manager')
    assert h.client.get(base+'/matching-results').status_code==404
    assert enqueue(h,base,manager,ext.id,'unassigned-blocked-key').status_code==404
    h.db.add(VacancyAssignment(user_id=h.users['manager'].id,vacancy_id=app.vacancy_id));h.db.commit()
    assert h.client.get(base+'/matching-results').status_code==200
    row=h.db.scalar(select(ScreeningResult))
    if h.db.bind.dialect.name=='postgresql':
        with pytest.raises(IntegrityError):
            with h.db.begin_nested():h.db.execute(text('UPDATE screening_results SET calculation=calculation WHERE id=:id'),{'id':row.id})
        # A fabricated cross-document insert is rejected by the migrated provenance trigger.
        with pytest.raises(IntegrityError):
            with h.db.begin_nested():
                h.db.execute(text('INSERT INTO screening_results(job_id,application_id,configuration_id,document_id,document_version,extraction_id,superseded_at_completion,calculation) VALUES (:j,:a,:c,:d,99,:e,false,\'{}\')'),dict(j=jid,a=app.id,c=doc['configuration_id'],d=doc['id'],e=ext.id))
    assert h.db.scalar(select(func.count()).select_from(ScreeningResult))==1


def test_newer_approval_does_not_rebind_matching_and_cross_scope_is_rejected(harness,monkeypatch):
    h=harness;app,doc,ext,base,head,wid=setup(h,monkeypatch)
    vacancy=vacancies.scoped(h.db,app.vacancy_id,h.users['hr'].id)
    newer=vacancies.clone(h.db,vacancy,h.users['hr'].id,doc['configuration_id'])
    # Read the created draft through the existing service result, never mutate approved records.
    draft=next(v for v in newer['versions'] if v['status']=='draft')
    saved=seed_scorecard(h.db,app.vacancy_id,draft['id'],h.users['hr'].id)
    version=next(v for v in saved['versions'] if v['id']==draft['id'])
    assert approve(h,{'id':app.vacancy_id},version,head).status_code==200
    queued=enqueue(h,base,head,ext.id);assert queued.status_code==202,queued.text
    snap=job_store.get(h.db,queued.json()['id']).payload
    assert snap['configuration_id']==doc['configuration_id']!=draft['id']
    current_ids={c.id for c in h.db.scalars(select(ScreeningCriterion).where(ScreeningCriterion.configuration_id==draft['id']))}
    assert {c['criterion_id'] for c in snap['criteria']}.isdisjoint(current_ids)
    wrong=f"/staff/applications/{h.applications['carol'].id}/resumes/{doc['id']}"
    assert h.client.get(wrong+'/matching-results').status_code==404
