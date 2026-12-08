import json
import time
from types import SimpleNamespace
import httpx
import pytest
from app.core.config import Settings
from app.services.rag_providers import LocalQwenEmbedding, LocalQwenReranker, embedding_provider
from app.services.document_processing import ProcessingError
from app.workers import handlers


def settings():
    return Settings(_env_file=None, local_model_api_key='s'*48,
        embedding_model='Qwen/Qwen3-Embedding-0.6B', embedding_dimensions=1024,
        rerank_model='Qwen/Qwen3-Reranker-0.6B')


def context():
    return SimpleNamespace(check=lambda: None, deadline=time.monotonic()+30)


def test_document_query_usage_and_private_transport():
    requests=[]
    def handle(request):
        requests.append(request)
        body=json.loads(request.content)
        assert request.headers['Authorization']=='Bearer '+'s'*48
        assert body['dimensions']==1024
        return httpx.Response(200,json={'model':body['model'],'dimensions':1024,
            'vectors':[[1.]*1024], 'input_tokens':7,'total_tokens':7})
    adapter=LocalQwenEmbedding(settings(),transport=httpx.MockTransport(handle))
    assert adapter.embed(['project'],context=context()).input_tokens==7
    assert adapter.embed_query(['role'],context=context()).total_tokens==7
    assert [json.loads(r.content)['input_type'] for r in requests]==['document','query']
    assert all('/embed'==r.url.path for r in requests)


@pytest.mark.parametrize('status',[401,302,422,500,503])
def test_no_hidden_retries_or_redirects(status):
    count=[]
    def handle(request):
        count.append(request)
        return httpx.Response(status,headers={'Location':'https://example.com'},json={'private':'never exposed'})
    adapter=LocalQwenEmbedding(settings(),transport=httpx.MockTransport(handle))
    error=handlers.TransientTaskError if status>=500 else ProcessingError
    with pytest.raises(error):adapter.embed(['project'],context=context())
    assert len(count)==1


@pytest.mark.parametrize('data',[
    {'model':'wrong','dimensions':1024,'vectors':[[1]]},
    {'model':'Qwen/Qwen3-Embedding-0.6B','dimensions':1024,'vectors':'wrong'},
])
def test_model_contract_mismatch(data):
    adapter=LocalQwenEmbedding(settings(),transport=httpx.MockTransport(lambda r:httpx.Response(200,json=data)))
    with pytest.raises(ProcessingError):adapter.embed(['x'],context=context())


def test_deadline_blocks_call_and_empty_configuration():
    adapter=LocalQwenEmbedding(settings(),transport=httpx.MockTransport(lambda r:pytest.fail('unexpected request')))
    ctx=context();ctx.deadline=time.monotonic()-1
    with pytest.raises(handlers.TaskTimedOut):adapter.embed(['x'],context=ctx)
    assert embedding_provider(Settings(_env_file=None,embedding_provider="",embedding_model="",embedding_dimensions=None)) is None


def test_reranking_permutation_and_empty_passages():
    cfg=settings()
    adapter=LocalQwenReranker(cfg,transport=httpx.MockTransport(lambda r:
        httpx.Response(200,json={'model':cfg.rerank_model,'order':[1,0]})))
    assert adapter.rank('role',['a','b'],context=context())==[1,0]
    assert adapter.rank('role',[],context=context())==[]
    with pytest.raises(ProcessingError):adapter.rank('role',['a'],context=context())


def test_response_size_cap():
    adapter=LocalQwenEmbedding(settings(),transport=httpx.MockTransport(lambda r:httpx.Response(200,content=b'x'*2000001)))
    with pytest.raises(ProcessingError):adapter.embed(['x'],context=context())
