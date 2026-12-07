"""Explicit opt-in live local inference with synthetic text in a fresh test schema."""
import os
import time
from types import SimpleNamespace
import pytest
from sqlalchemy import select
from test_jobs_postgresql import queue  # noqa: F401
from test_admin_concurrency import isolated_admin_engine  # noqa: F401
from test_library_postgresql import upload,worker
from app.core.config import Settings
from app.crud import library as store
from app.models.library import LibraryModelCall
from app.services import library,rag_indexing,project_retrieval
from app.schemas.library import RetrievalRequest


@pytest.mark.skipif(os.getenv('LOCAL_QWEN_LIVE_TESTS')!='true',reason='Explicit local Qwen live check only')
def test_live_native_index_and_retrieve(queue,monkeypatch):
    q=queue;configured=Settings()
    for name in ('embedding_provider','embedding_model','embedding_dimensions','rerank_provider',
                 'rerank_model','rag_rerank_enabled','local_model_api_key','local_model_timeout_seconds'):
        setattr(q.settings,name,getattr(configured,name))
    q.settings.local_model_base_url='http://127.0.0.1:8020'
    q.settings.job_max_runtime_seconds=120
    for module in (library,rag_indexing,project_retrieval):
        monkeypatch.setattr(module,'get_settings',lambda:q.settings)
    # Synthetic fixture PDF only; no real candidate or company content.
    item=upload(q)
    assert worker(q).tick()
    with q.sessions() as db:
        assert store.version(db,item.version).status=='ready'
        db.rollback()
        result=project_retrieval.retrieve(db,q.user_id,
            RetrievalRequest(document_ids=[item.doc],query='Python project'),
            context=SimpleNamespace(check=lambda:None,data_sessions=q.sessions,deadline=time.monotonic()+90))
        assert result['items'] and result['reranked']
        assert all(row['document_id']==item.doc for row in result['items'])
        calls=list(db.scalars(select(LibraryModelCall)))
        assert len(calls)==2 and all(row.status=='completed' and row.input_tokens>0 for row in calls)
