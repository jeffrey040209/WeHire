import threading
from concurrent.futures import ThreadPoolExecutor
from fastapi.testclient import TestClient
from app.config import Settings
from app.main import create_app

KEY='a'*48


class FakeEngine:
    device='cpu'
    def embed(self,texts,input_type):
        return {'model':'Qwen/Qwen3-Embedding-0.6B','dimensions':1024,
                'vectors':[[1.]+[0.]*1023 for _ in texts],'input_tokens':3,'total_tokens':3}
    def rank(self,query,passages):
        return {'model':'Qwen/Qwen3-Reranker-0.6B','order':list(reversed(range(len(passages))))}


def client(engine=None,queue=60):
    cfg=Settings(_env_file=None,local_model_api_key=KEY,local_model_queue_seconds=queue)
    return TestClient(create_app(cfg,lambda _:engine or FakeEngine()))


def payload():
    return {'model':'Qwen/Qwen3-Embedding-0.6B','dimensions':1024,'input_type':'document','texts':['project']}


def test_auth_contract_health_and_no_store():
    with client() as c:
        assert c.get('/health').status_code==401
        headers={'Authorization':'Bearer '+KEY}
        assert c.get('/health',headers=headers).json()['device']=='cpu'
        response=c.post('/embed',headers=headers,json=payload())
        assert response.status_code==200 and len(response.json()['vectors'][0])==1024
        assert response.headers['cache-control']=='no-store'
        bad=payload();bad['model']='wrong'
        assert c.post('/embed',headers=headers,json=bad).status_code==409
        bad=payload();bad['texts']=['']
        assert c.post('/embed',headers=headers,json=bad).status_code==422
        bad=payload();bad['private']='secret-content'
        response=c.post('/embed',headers=headers,json=bad)
        assert response.status_code==422 and 'secret-content' not in response.text
        assert c.post('/embed',headers=headers,content=b'x'*1048577).status_code==413
        assert c.get('/docs').status_code==404
        assert c.post('/rerank',headers=headers,json={
            'model':'Qwen/Qwen3-Reranker-0.6B','query':'q','passages':['a','b']}).json()['order']==[1,0]


def test_busy_is_bounded_and_errors_hide_text():
    entered=threading.Event();release=threading.Event()
    class Slow(FakeEngine):
        def embed(self,*args):
            entered.set();release.wait(5)
            raise RuntimeError('private document and credentials')
    # The wait for a turn is bounded: past it, a request is told the service is busy.
    with client(Slow(),queue=0.2) as c, ThreadPoolExecutor() as pool:
        h={'Authorization':'Bearer '+KEY}
        pending=pool.submit(c.post,'/embed',headers=h,json=payload())
        assert entered.wait(3)
        assert c.post('/embed',headers=h,json=payload()).status_code==503
        release.set();response=pending.result()
        assert response.status_code==503 and 'private document' not in response.text


def test_parallel_requests_wait_their_turn():
    active=[0];most=[0];guard=threading.Lock()
    class Steady(FakeEngine):
        def embed(self,*args):
            with guard: active[0]+=1;most[0]=max(most[0],active[0])
            threading.Event().wait(0.1)
            with guard: active[0]-=1
            return super().embed(*args)
    with client(Steady(),queue=5) as c, ThreadPoolExecutor(4) as pool:
        h={'Authorization':'Bearer '+KEY}
        codes=list(pool.map(lambda _:c.post('/embed',headers=h,json=payload()).status_code,range(4)))
    # Four at once all succeed, one inference at a time.
    assert codes==[200]*4 and most[0]==1
