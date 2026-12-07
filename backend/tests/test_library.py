"""File validation, private library API and deterministic Unicode chunk windows."""
import pytest
from sqlalchemy import select,func
from test_auth import harness,ORIGIN
from test_vacancies import headers
from test_documents import docx,pdf,text_pdf
from app.core.config import Settings
from app.schemas.evidence import SourceSegment
from app.services import library,project_retrieval
from app.services.rag_chunking import chunks,tokenizer
from app.models.library import LibraryDocument,LibraryContent,LibraryVersion
from app.models import ProcessingJob


def test_chunk_windows_preserve_sources_and_unicode():
    text=('你好，这是项目文档。 Python APIs work well. 🧑🏽‍💻 ')*60
    segment=SourceSegment(key='s000001',location='pdf/page/2',page=2,text=text)
    rows=chunks([segment],64,12)
    assert len(rows)>2 and rows[0].start_char==0 and rows[-1].end_char==len(text)
    for row in rows:
        assert row.text==text[row.start_char:row.end_char] and '\ufffd' not in row.text
        assert row.token_count<=64 and row.page==2
    assert all(b.start_char<=a.end_char for a,b in zip(rows,rows[1:]))
    with pytest.raises(ValueError):chunks([segment],32,32)
    with pytest.raises(ValueError):chunks([segment],32,0,max_chunks=1)


def test_config_placeholders_and_bounds():
    assert Settings(_env_file=None,embedding_dimensions='').embedding_dimensions is None
    for values in [{'rag_chunk_size':32,'rag_chunk_overlap':32},{'rag_final_top_n':20,'rag_retrieval_top_k':5},{'embedding_dimensions':0}]:
        with pytest.raises(ValueError):Settings(_env_file=None,**values)


def prepare(h,monkeypatch):
    # Exercise pending configuration independently of developer model settings.
    h.settings.embedding_provider=''
    monkeypatch.setattr(library,'get_settings',lambda:h.settings)
    monkeypatch.setattr(project_retrieval,'get_settings',lambda:h.settings)
    return {**headers(h),'Idempotency-Key':'library-upload-test-001'}


def test_private_upload_replay_replacement_download_archive(harness,monkeypatch):
    h=harness;head=prepare(h,monkeypatch);original_data=docx()
    def upload(path='/staff/documents',key='library-upload-test-001',data=None,name='project.docx'):
        return h.client.post(path,headers={**head,'Idempotency-Key':key},files={'file':(name,data or original_data,'application/octet-stream')})
    first=upload();assert first.status_code==201,first.text
    doc=first.json();identifier=doc['id'];version=doc['versions'][0]['id']
    assert upload().status_code==200
    assert upload(data=docx(document=b'<invalid/>')).status_code==422
    assert upload(data=pdf(),name='other.pdf').status_code==409
    assert h.db.scalar(select(func.count()).select_from(LibraryDocument))==1
    job=h.db.scalar(select(ProcessingJob));assert job.task_type=='library.index' and job.vacancy_id is None
    original=h.client.get(f'/staff/documents/{identifier}/versions/{version}/download')
    assert original.content==original_data and 'attachment' in original.headers['content-disposition'] and original.headers['cache-control']=='no-store'
    assert h.client.post('/staff/documents/retrieval-preview',headers=head,json={'document_ids':[identifier],'query':'Project purpose'}).status_code==503
    assert h.client.post('/staff/documents',headers={'Origin':ORIGIN},files={'file':('project.docx',docx())}).status_code==403
    headers(h,'manager')
    assert h.client.get('/staff/documents').json()['items']==[]
    assert h.client.get(f'/staff/documents/{identifier}').status_code==404
    assert h.client.get(f'/staff/jobs/{job.id}').status_code==404
    assert h.client.post('/staff/documents/retrieval-preview',headers=headers(h,'manager'),json={'document_ids':[identifier],'query':'Project purpose'}).status_code==404
    headers(h,'bob');assert h.client.get('/staff/documents').status_code==403
    headers(h);head=prepare(h,monkeypatch)
    replaced=upload(f'/staff/documents/{identifier}/versions','library-replacement-001',pdf(),'project.pdf')
    assert replaced.status_code==201,replaced.text
    assert [v['version'] for v in replaced.json()['versions']]==[2,1]
    assert h.client.get(f'/staff/documents/{identifier}/versions/{version}/download').content==original_data
    assert h.client.post(f'/staff/documents/{identifier}/archive',headers=head).status_code==200
    assert h.client.get(f'/staff/documents/{identifier}').status_code==404
    assert h.client.get(f'/staff/documents/{identifier}/versions/{version}/download').status_code==404
    assert h.db.scalar(select(func.count()).select_from(LibraryContent))==2


@pytest.mark.parametrize('name,data',[('spoof.pdf',b'hello'),('encrypted.pdf',pdf(encrypted=True)),('active.pdf',pdf(active=True)),('project.docx',docx({'word/vbaProject.bin':b'bad'}))])
def test_unsafe_files(harness,monkeypatch,name,data):
    h=harness;head=prepare(h,monkeypatch)
    r=h.client.post('/staff/documents',headers=head,files={'file':(name,data)})
    assert r.status_code in {415,422},r.text
    assert h.db.scalar(select(func.count()).select_from(LibraryDocument))==0


def test_database_original_history_guard(harness,monkeypatch):
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError
    h=harness
    if h.db.bind.dialect.name!='postgresql':pytest.skip('PostgreSQL history trigger')
    head=prepare(h,monkeypatch)
    assert h.client.post('/staff/documents',headers=head,files={'file':('project.docx',docx())}).status_code==201
    with pytest.raises(IntegrityError):
        with h.db.begin_nested():h.db.execute(text('UPDATE library_contents SET file_bytes=file_bytes'))
