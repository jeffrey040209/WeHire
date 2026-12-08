"""Real pgvector/worker tests with synthetic embeddings; no provider calls."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import time
from types import SimpleNamespace
from threading import Lock, get_ident
import pytest
from sqlalchemy import select,func,text,event
from sqlalchemy.exc import IntegrityError
from test_jobs_postgresql import queue  # noqa: F401
from test_admin_concurrency import isolated_admin_engine  # noqa: F401
from test_documents import text_pdf,docx,pdf
from test_evidence_postgresql import claim,context
from app.crud import jobs as jobs_store,library as store
from app.models.library import LibraryContent,LibraryDocument,LibraryVersion,LibraryIndex,LibraryChunk,LibraryEmbedding,LibraryModelCall
from app.schemas.library import IndexSnapshot,RetrievalRequest
from app.services import library,rag_indexing,rag_providers,project_retrieval,jobs
from app.services.rag_providers import EmbeddingResponse
from app.services.document_processing import ProcessingError
from app.workers.process_jobs import Worker
from app.schemas.evidence import ParsedDocument


class FakeEmbedding:
    def __init__(self,q):
        self.q=q;self.calls=0
        self.connections={}
        self.lock=Lock()
        # Heartbeats legitimately use another thread/transaction during a provider call.
        # Assert that the calling thread released its DB connection, not that the entire pool is idle.
        def checkout(connection, record, proxy):
            with self.lock:self.connections[id(record)]=get_ident()
        def checkin(connection, record):
            with self.lock:self.connections.pop(id(record),None)
        event.listen(q.engine,"checkout",checkout)
        event.listen(q.engine,"checkin",checkin)
    def embed(self,texts,*,context):
        with self.lock:
            assert get_ident() not in self.connections.values(),'Provider caller must not hold a DB transaction'
        self.calls+=1
        return EmbeddingResponse(vectors=[[1.,0.,0.] for _ in texts],input_tokens=13,total_tokens=13)


def prepare(q,monkeypatch,configured=False):
    for module in [library,rag_indexing,project_retrieval]:monkeypatch.setattr(module,'get_settings',lambda:q.settings)
    q.settings.embedding_provider='synthetic' if configured else ''
    q.settings.embedding_model='synthetic-test-model' if configured else ''
    q.settings.embedding_dimensions=3 if configured else None
    provider=FakeEmbedding(q)
    monkeypatch.setattr(rag_providers,'embedding_provider',lambda s:provider if configured else None)
    return provider


def upload(q,key='library-request-001',data=None,name='project.pdf',document_id=None):
    with q.sessions() as db:
        raw=data or text_pdf();kind='pdf' if name.endswith('.pdf') else 'docx'
        result=library.upload(db,q.user_id,name,raw,kind,key,document_id)
        row=result['versions'][0]
        return SimpleNamespace(doc=result['id'],version=row['id'],job=row['job_id'])


def worker(q):
    w=Worker(sessions=q.sessions);w.register();return w


def test_pending_configuration_parses_without_model(queue,monkeypatch):
    q=queue;provider=prepare(q,monkeypatch);item=upload(q)
    assert worker(q).tick()
    with q.sessions() as db:
        row=store.version(db,item.version);assert row.status=='awaiting_configuration' and row.active_index_job_id is None
        assert store.source_chunks(db,store.index_for_job(db,item.job).id)[0].location=='pdf/page/1'
        assert db.scalar(select(func.count()).select_from(LibraryEmbedding))==0
        assert db.scalar(select(func.count()).select_from(LibraryModelCall))==0
        assert jobs_store.get(db,item.job).status=='succeeded'
    assert provider.calls==0


def test_real_vector_search_is_scoped_and_archive_invalidates(queue,monkeypatch):
    q=queue;provider=prepare(q,monkeypatch,True);one=upload(q);two=upload(q,'library-request-002',docx(),'technical.docx')
    w=worker(q);assert w.tick();assert w.tick()
    ctx=SimpleNamespace(check=lambda:None,data_sessions=q.sessions)
    with q.sessions() as db:
        result=project_retrieval.retrieve(db,q.user_id,RetrievalRequest(document_ids=[one.doc],query='Python'),context=ctx)
        assert result['items'] and all(h['document_id']==one.doc and h['location']=='pdf/page/1' for h in result['items'])
        docx_preview=library.preview(db,two.doc,two.version,q.user_id)
        assert docx_preview['chunks'][0]['location'].startswith('word/document.xml')
        q.settings.embedding_model='different-test-model'
        with pytest.raises(library.LibraryError):project_retrieval.retrieve(db,q.user_id,RetrievalRequest(document_ids=[one.doc],query='Python'),context=ctx)
        db.rollback();q.settings.embedding_model='synthetic-test-model'
        library.archive(db,one.doc,q.user_id)
        with pytest.raises(library.LibraryError):project_retrieval.retrieve(db,q.user_id,RetrievalRequest(document_ids=[one.doc],query='Python'),context=ctx)
        db.rollback()
        calls=list(db.scalars(select(LibraryModelCall)))
        assert len(calls)==3 and all(c.input_tokens==13 and c.total_tokens==13 and c.status=='completed' for c in calls)
        assert all('Python' not in str(c.model) for c in calls)


def test_retry_concurrency_atomic_completion_and_lease_fencing(queue,monkeypatch):
    q=queue;prepare(q,monkeypatch,True)
    with ThreadPoolExecutor(max_workers=4) as pool:items=list(pool.map(lambda _:upload(q),range(4)))
    assert len({i.doc for i in items})==1 and len({i.job for i in items})==1
    item=items[0];lease=claim(q,item.job);snapshot=IndexSnapshot.model_validate(lease.payload)
    result=rag_indexing.process(context(q,lease),snapshot)
    with q.sessions() as db:
        assert jobs.complete(db,lease,result);db.rollback()
    with q.sessions() as db:
        assert store.index_for_job(db,item.job) is None
        assert db.scalar(select(func.count()).select_from(LibraryModelCall))==1
        job=jobs_store.get(db,item.job);job.lease_expires_at=jobs_store.clock(db)-timedelta(seconds=1);db.commit()
        assert not jobs.complete(db,lease,result)
        jobs.recover(db);job.available_at=jobs_store.clock(db)-timedelta(seconds=1);db.commit()
    new=claim(q,item.job)
    data=rag_indexing.process(context(q,new),snapshot)
    def complete(_):
        with q.sessions() as db:
            done=jobs.complete(db,new,data);db.commit();return done
    with ThreadPoolExecutor(max_workers=2) as pool:assert sorted(pool.map(complete,range(2)))==[False,True]
    with q.sessions() as db:
        assert db.scalar(select(func.count()).select_from(LibraryIndex))==1
        assert store.version(db,item.version).status=='ready'
        assert db.scalar(select(func.count()).select_from(LibraryModelCall))==2


@pytest.mark.parametrize('kind',['scan','truncated','invalid_vector','provider_failure'])
def test_incomplete_processing_never_publishes_index(queue,monkeypatch,kind):
    q=queue;provider=prepare(q,monkeypatch,True)
    item=upload(q,data=pdf() if kind=='scan' else None)
    if kind=='truncated':
        monkeypatch.setattr(rag_indexing,'parse_original',lambda *a:ParsedDocument(segments=[],status='extracted',truncated=True))
    if kind=='invalid_vector':monkeypatch.setattr(provider,'embed',lambda *a,**k:EmbeddingResponse(vectors=[[1.,0.]],input_tokens=9,total_tokens=9))
    if kind=='provider_failure':
        def fail(*a,**k):raise RuntimeError('private payload must not appear in safe errors')
        monkeypatch.setattr(provider,'embed',fail)
    assert worker(q).tick()
    with q.sessions() as db:
        row=store.version(db,item.version);assert row.active_index_job_id is None
        job=jobs_store.get(db,item.job)
        assert job.status==('succeeded' if kind=='scan' else 'failed')
        assert library.detail(db,item.doc,q.user_id)['versions'][0]['status']==('needs_ocr' if kind=='scan' else 'failed')
        if kind=='invalid_vector':
            call=db.scalar(select(LibraryModelCall));assert call.status=='failed' and call.total_tokens==9


def test_replacement_and_reindex_supersede_atomic_publication(queue,monkeypatch):
    q=queue;prepare(q,monkeypatch,True);item=upload(q);lease=claim(q,item.job)
    data=rag_indexing.process(context(q,lease),IndexSnapshot.model_validate(lease.payload))
    new=upload(q,'replacement-rag-001',docx(),'new.docx',item.doc)
    with q.sessions() as db:
        assert jobs.complete(db,lease,data);db.commit()
        assert store.version(db,item.version).active_index_job_id is None
        assert jobs_store.result(db,item.job).data['status']=='superseded'
    w=worker(q);assert w.tick()
    with q.sessions() as db:
        assert store.version(db,new.version).status=='ready'
        outcome=library.reindex(db,new.doc,q.user_id,'explicit-reindex-001')
        assert store.version(db,new.version).active_index_job_id is None
        assert library.reindex(db,new.doc,q.user_id,'explicit-reindex-001')['id']==outcome['id']
    assert w.tick()
    with q.sessions() as db:
        assert store.version(db,new.version).status=='ready'
        with pytest.raises(ValueError):
            row=db.get(LibraryContent,1);row.file_bytes=b'changed';db.flush()
        db.rollback()


def test_optional_reranker_blocking_order_and_revoked_sources(queue,monkeypatch):
    q=queue;provider=prepare(q,monkeypatch,True);one=upload(q);two=upload(q,'rerank-second-001',docx(),'second.docx')
    w=worker(q);assert w.tick();assert w.tick()
    ctx=SimpleNamespace(check=lambda:None,data_sessions=q.sessions)
    request=RetrievalRequest(document_ids=[one.doc,two.doc],query='Project technologies')
    q.settings.rag_rerank_enabled=True
    # Explicitly unconfigured, even when Compose inherits local Qwen settings.
    q.settings.rerank_provider="";q.settings.rerank_model=""
    with q.sessions() as db:
        with pytest.raises(library.LibraryError) as error:project_retrieval.retrieve(db,q.user_id,request,context=ctx)
        assert error.value.status==503
    assert provider.calls==2
    q.settings.rerank_provider='synthetic';q.settings.rerank_model='synthetic-reranker'
    class Ranker:
        def rank(self,query,passages,*,context):
            assert q.engine.pool.checkedout()==0
            return list(reversed(range(len(passages))))
    monkeypatch.setattr(rag_providers,'reranking_provider',lambda s:Ranker())
    with q.sessions() as db:
        result=project_retrieval.retrieve(db,q.user_id,request,context=ctx)
        assert result['reranked'] and result['items'][0]['document_id']==two.doc
    class Archiver:
        def rank(self,query,passages,*,context):
            with q.sessions() as db:library.archive(db,one.doc,q.user_id)
            return list(range(len(passages)))
    monkeypatch.setattr(rag_providers,'reranking_provider',lambda s:Archiver())
    with q.sessions() as db:
        with pytest.raises(library.LibraryError) as error:project_retrieval.retrieve(db,q.user_id,request,context=ctx)
        assert error.value.status==404


def test_missing_embedding_usage_remains_unknown(queue,monkeypatch):
    q=queue;provider=prepare(q,monkeypatch,True);item=upload(q)
    monkeypatch.setattr(provider,'embed',lambda texts,**k:EmbeddingResponse(vectors=[[1.,0.,0.] for _ in texts]))
    assert worker(q).tick()
    with q.sessions() as db:
        call=db.scalar(select(LibraryModelCall).where(LibraryModelCall.job_id==item.job))
        assert call.status=='completed' and call.input_tokens is None and call.total_tokens is None
