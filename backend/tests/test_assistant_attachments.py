"""Multiple attachment references, native tool calls and authenticated file access."""
import json
import pytest
from sqlalchemy import event, select
from sqlalchemy.exc import IntegrityError
from langchain_core.messages import AIMessage, ToolMessage
from test_auth import harness  # noqa: F401
from test_documents import setup, upload, docx
from test_assessments import legacy
from test_assistant import Recorder, context, snapshot
from test_vacancies import headers
from app.agents import staff_assistant
from app.core.config import Settings
from app.crud import assistant as chat_store, jobs as job_store
from app.models import VacancyAssignment
from app.models.assessment import AssessmentImage
from app.schemas.assistant import ApplicationInput, AttachmentListInput, AssistantResult, MessageInput
from app.services import assessments, assistant, assistant_attachments, assistant_reads, jobs
from app.db.soft_delete import soft_delete


def attachment_fixture(h, monkeypatch):
    application, path, head = setup(h, monkeypatch)
    monkeypatch.setattr(assessments, 'get_settings', lambda: h.settings)
    resume = upload(h, path, head)
    assert resume.status_code == 201, resume.text
    for kind, provider in [('disc', '123test'), ('iq', 'mensa')]:
        legacy(h.db, application.id, h.users['bob'].id, kind, provider, count=3, key=f'chat-files-{kind}-001')
    headers(h, 'hr')
    return application


def test_all_screenshots_and_resume_metadata_pagination_no_bytes(harness, monkeypatch):
    h=harness; app=attachment_fixture(h, monkeypatch)
    statements=[]
    def record(conn, cursor, statement, parameters, context, many): statements.append(statement)
    event.listen(h.db.bind, 'before_cursor_execute', record)
    try:
        value, refs=assistant_reads.read(h.db, h.users['hr'].id, 'get_application_attachments',
            AttachmentListInput(application_id=app.id, limit=25))
    finally:
        event.remove(h.db.bind, 'before_cursor_execute', record)
    files=[r for r in refs if r.get('type')=='attachment']
    assert len(files)==value['total']==7
    assert [f['kind'] for f in files].count('disc')==3
    assert [f['kind'] for f in files].count('iq')==3
    assert not any('file_bytes' in sql.lower() or 'assessment_image_contents' in sql.lower() for sql in statements)
    assert all('url' not in row for row in value['items'])
    assert all(assistant_attachments.visible(h.db,h.users['hr'].id,f) for f in files)
    pages=[]
    for offset in range(0,7,2):
        data, _=assistant_attachments.listing(h.db,h.users['hr'].id,
            AttachmentListInput(application_id=app.id,limit=2,offset=offset))
        pages.extend(row['id'] for row in data['items'])
        assert data['has_more']==(offset<6)
    assert pages==[f['id'] for f in files]
    for f in files:
        response=h.client.get(f['url'])
        assert response.status_code==200,response.text
        assert response.headers['cache-control']=='no-store'
        assert response.headers['x-content-type-options']=='nosniff'
    for changes in [{'url':'https://evil.invalid/file'}, {'record_id':99999}, {'size_bytes':1}, {'application_id':99999}]:
        assert not assistant_attachments.visible(h.db,h.users['hr'].id,{**files[0],**changes})
    headers(h,'manager')
    assert h.client.get(files[0]['url']).status_code==404
    with pytest.raises(Exception) as caught:
        assistant_attachments.listing(h.db,h.users['manager'].id,AttachmentListInput(application_id=app.id))
    assert caught.value.status==404
    headers(h,'carol')
    assert h.client.get(files[0]['url']).status_code==403


def test_history_versions_archived_files_and_empty_kind(harness,monkeypatch):
    h=harness;app=attachment_fixture(h,monkeypatch)
    headers(h,'bob')
    head=headers(h,'bob')
    # Submitted resumes are final now; applications from before that rule can still hold two versions.
    from app.services import application_policy
    with pytest.MonkeyPatch.context() as legacy_rules:
        legacy_rules.setattr(application_policy,'can_submit',lambda *args:True)
        replacement=upload(h,f'/applications/{app.id}/resumes',{**head,'Idempotency-Key':'chat-docx-version'},docx(),'resume.docx')
    assert replacement.status_code==201,replacement.text
    headers(h,'hr')
    latest,_=assistant_attachments.listing(h.db,h.users['hr'].id,AttachmentListInput(application_id=app.id,kind='resume'))
    assert latest['total']==1 and latest['items'][0]['version']==2
    history,refs=assistant_attachments.listing(h.db,h.users['hr'].id,AttachmentListInput(application_id=app.id,kind='resume',include_history=True))
    assert history['total']==2
    assert [f['version'] for f in refs]==[2,1]
    image=h.db.scalar(select(AssessmentImage))
    _,disc=assistant_attachments.listing(h.db,h.users['hr'].id,AttachmentListInput(application_id=app.id,kind='disc'))
    old=next(f for f in disc if f['record_id']==image.id)
    if h.db.bind.dialect.name == 'postgresql':
        # PostgreSQL deliberately prevents edits to immutable image records.
        with pytest.raises(IntegrityError):
            with h.db.begin_nested():
                soft_delete(h.db, image)
                h.db.flush()
        h.db.refresh(image)
        assert assistant_attachments.visible(h.db,h.users['hr'].id,old)
        # Archiving the owning application still revokes access to originals and cards.
        soft_delete(h.db, app);h.db.commit()
        assert not assistant_attachments.visible(h.db,h.users['hr'].id,old)
        assert h.client.get(old['url']).status_code==404
        return
    soft_delete(h.db,image);h.db.commit()
    assert not assistant_attachments.visible(h.db,h.users['hr'].id,old)
    assert h.client.get(old['url']).status_code==404
    after,_=assistant_attachments.listing(h.db,h.users['hr'].id,AttachmentListInput(application_id=app.id,kind='disc'))
    assert after['total']==2


def test_native_tool_returns_every_attachment_without_sending_file_urls():
    refs=[{'type':'attachment','id':f'attachment:disc:{i}','application_id':15,'vacancy_id':1,
        'record_id':i,'submission_id':2,'kind':'disc','version':1,'label':f'DISC {i}',
        'filename':f'result-{i}.png','media_type':'image/png','size_bytes':100,
        'url':f'/staff/applications/15/assessments/2/images/{i}'} for i in range(1,4)]
    class Provider:
        calls=0
        def request_tools(self, snap, messages, *args, **kwargs):
            self.calls+=1
            if self.calls==1:
                return AIMessage(content='',tool_calls=[{'id':'files','name':'get_application_attachments','args':{'application_id':15,'kind':'disc'}}])
            tool=next(m for m in messages if isinstance(m,ToolMessage))
            assert '/images/' not in tool.content and 'file_bytes' not in tool.content
            assert len(json.loads(tool.content)['references'])==3
            # Even if the model cites only one screenshot, all authorised returned images are rendered.
            return AIMessage(content='',tool_calls=[{'id':'answer','name':'submit_staff_answer','args':
                {'kind':'factual','answer':'Here are the **three DISC images**.','reference_ids':['attachment:disc:1']}}])
    result=staff_assistant.run(context(Recorder()),snapshot(),[],lambda *_:{'data':{'total':3},'references':refs},provider=Provider())
    assert result['references']==[]
    assert len(result['attachments'])==3
    assert AssistantResult.model_validate({'answer':'Old answer','references':[]}).attachments==[]


def test_private_history_persists_all_files_and_hides_revoked_access(harness,monkeypatch):
    h=harness;app=attachment_fixture(h,monkeypatch)
    monkeypatch.setattr(assistant,'get_settings',lambda:Settings(_env_file=None,llm_api_key='synthetic',llm_model='mock'))
    user=h.users['hr'].id
    cid=assistant.create(h.db,user)['id']
    jid=assistant.enqueue(h.db,user,cid,MessageInput(content='Show all my files'),'chat-attachments-001')['id']
    job=job_store.get(h.db,jid)
    _,refs=assistant_attachments.listing(h.db,user,AttachmentListInput(application_id=app.id))
    data={'answer':'All seven files are attached.','references':[],'attachments':refs}
    assert len(assistant.finish(h.db,job,data)['attachments'])==7
    h.db.commit()
    assistant.finish(h.db,job,data);h.db.commit()
    assert len(assistant.history(h.db,user,cid)['items'])==2
    history=assistant.history(h.db,user,cid)['items'][-1]
    assert len(history['attachments'])==7 and history['references']==[]
    h.db.delete(h.db.scalar(select(VacancyAssignment).where(VacancyAssignment.user_id==user,VacancyAssignment.vacancy_id==app.vacancy_id)))
    h.db.commit()
    hidden=assistant.history(h.db,user,cid)['items'][-1]
    assert hidden['attachments']==[] and 'Access to' in hidden['content']
    assert h.client.get(refs[0]['url']).status_code==404
    with pytest.raises(jobs.JobError): assistant.finish(h.db,job,data)


def test_assessment_summary_attaches_disc_and_iq_charts_and_saves_them(harness, monkeypatch):
    h=harness;app,_,_=setup(h,monkeypatch);headers(h,'hr')
    monkeypatch.setattr(assistant,'get_settings',lambda:Settings(_env_file=None,llm_api_key='synthetic',llm_model='mock'))
    monkeypatch.setattr(assessments,'listing',lambda *a,**k:{'builtin_disc':{'scores':{'factors':[]}},'builtin_iq':{'result':{'iq':106}},'items':[]})
    user=h.users['hr'].id
    value,refs=assistant_reads.read(h.db,user,'get_assessment_summary',ApplicationInput(application_id=app.id))
    charts=[r for r in refs if r.get('type')=='result']
    assert [c['id'] for c in charts]==[f'result:disc:{app.id}',f'result:iq:{app.id}']
    assert value['separate_from_suitability']
    assert assistant.references_visible(h.db,user,charts)
    for tampered in [{**charts[0],'vacancy_id':app.vacancy_id+1},{**charts[0],'label':'Invented'},
            {**charts[0],'application_id':app.id+1},{**charts[0],'kind':'resume'}]:
        assert not assistant.references_visible(h.db,user,[tampered])
    # Only built-in results that exist become charts.
    monkeypatch.setattr(assessments,'listing',lambda *a,**k:{'builtin_disc':None,'builtin_iq':{'result':{}},'items':[]})
    _,only=assistant_reads.read(h.db,user,'get_assessment_summary',ApplicationInput(application_id=app.id))
    assert [r['kind'] for r in only if r.get('type')=='result']==['iq']
    cid=assistant.create(h.db,user)['id']
    jid=assistant.enqueue(h.db,user,cid,MessageInput(content='Show DISC and IQ for this application'),'chat-results-001')['id']
    saved=assistant.finish(h.db,job_store.get(h.db,jid),{'answer':'Both results are below.','references':[],'results':charts})
    h.db.commit()
    assert len(saved['results'])==2
    item=assistant.history(h.db,user,cid)['items'][-1]
    assert item['results']==charts and item['references']==[] and item['attachments']==[]
    h.db.delete(h.db.scalar(select(VacancyAssignment).where(VacancyAssignment.user_id==user,VacancyAssignment.vacancy_id==app.vacancy_id)))
    h.db.commit()
    assert assistant.history(h.db,user,cid)['items'][-1]['results']==[]


def test_native_assessment_tool_returns_charts_even_when_not_cited():
    charts=[{'type':'result','id':f'result:{k}:15','application_id':15,'vacancy_id':1,'kind':k,
        'label':f'Application 15 {k.upper()} result'} for k in ('disc','iq')]
    app_ref={'id':'application:15','vacancy_id':1,'label':'Application 15','url':'/staff/resumes?vacancy_id=1&application_id=15'}
    class Provider:
        calls=0
        def request_tools(self, snap, messages, *args, **kwargs):
            self.calls+=1
            if self.calls==1:
                return AIMessage(content='',tool_calls=[{'id':'a','name':'get_assessment_summary','args':{'application_id':15}}])
            return AIMessage(content='',tool_calls=[{'id':'answer','name':'submit_staff_answer','args':
                {'kind':'factual','answer':'**Application 15** results are below.','reference_ids':['application:15','result:iq:15']}}])
    result=staff_assistant.run(context(Recorder()),snapshot(),[],lambda *_:{'data':{},'references':[app_ref,*charts]},provider=Provider())
    assert [r['id'] for r in result['references']]==['application:15']
    assert [r['id'] for r in result['results']]==['result:disc:15','result:iq:15']
    assert AssistantResult.model_validate({'answer':'Old answer','references':[]}).results==[]


def test_stop_cancels_queued_and_running_chat_and_discards_late_answers(harness, monkeypatch):
    h=harness;app,_,_=setup(h,monkeypatch)
    monkeypatch.setattr(assistant,'get_settings',lambda:Settings(_env_file=None,llm_api_key='synthetic',llm_model='mock'))
    head=headers(h,'hr');user=h.users['hr'].id
    cid=assistant.create(h.db,user)['id']
    # Queued: stopped over HTTP, then a new message can be sent straight away.
    first=assistant.enqueue(h.db,user,cid,MessageInput(content='First question'),'chat-stop-0001')['id']
    stopped=h.client.post(f'/staff/assistant/jobs/{first}/stop',headers=head)
    assert stopped.status_code==200,stopped.text
    assert stopped.json()['status']=='failed' and stopped.json()['stopped'] and stopped.json()['result'] is None
    assert h.client.post(f'/staff/assistant/jobs/{first}/stop',headers=head).json()['stopped']
    assert h.client.post(f'/staff/assistant/jobs/{first}/stop',headers={'Origin':head['Origin']}).status_code==403
    # Running: the worker's lease is revoked and its late answer is never saved.
    second=assistant.enqueue(h.db,user,cid,MessageInput(content='Second question'),'chat-stop-0002')['id']
    worker=job_store.register_worker(h.db,'stop-worker');h.db.commit()
    lease=jobs.claim(h.db,worker.id);h.db.commit()
    assert lease.job_id==second
    assert assistant.stop(h.db,user,second)['stopped']
    assert not jobs.heartbeat(h.db,lease)
    assert not jobs.complete(h.db,lease,{'answer':'Too late.','references':[]})
    assert not jobs.fail(h.db,lease,'execution_failed')
    h.db.commit()
    assert job_store.get(h.db,second).failure_code=='cancelled'
    assert [(m['role'],m['stopped']) for m in assistant.history(h.db,user,cid)['items']]==[('user',True),('user',True)]
    # Finished answers are kept; other staff cannot stop someone else's job.
    third=assistant.enqueue(h.db,user,cid,MessageInput(content='Third question'),'chat-stop-0003')['id']
    lease=jobs.claim(h.db,worker.id);h.db.commit()
    assert jobs.complete(h.db,lease,{'answer':'Done.','references':[]});h.db.commit()
    kept=assistant.stop(h.db,user,third)
    assert kept['status']=='succeeded' and not kept['stopped'] and kept['result']['answer']=='Done.'
    assert [m['stopped'] for m in assistant.history(h.db,user,cid)['items']]==[True,True,False,False]
    with pytest.raises(jobs.JobError):
        assistant.stop(h.db,h.users['manager'].id,third)
