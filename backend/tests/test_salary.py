"""Public research and salary contracts. All provider responses are synthetic."""
import json
import time
from types import SimpleNamespace
from decimal import Decimal
import httpx
import pytest
from langchain_core.messages import AIMessage, ToolMessage
from pydantic import ValidationError
from app.core.config import Settings
from app.tools.tavily_search import TavilySearch, SearchError, sources, public_url
from app.schemas.salary import ResearchSnapshot, PublicSource, Interpretation, ResearchRequest
from app.services.salary_scoring import calculate, validate_evidence
from app.agents.salary_research import run


def tool_plan(snapshot):
    return AIMessage(content="", tool_calls=[
        {"name":"tavily_basic_search", "args":{"query":query}, "id":f"call-{index}"}
        for index, query in enumerate(snapshot.queries)])


def snapshot(**changes):
    values=dict(revision=1,public_search_confirmed=True,configuration_id=1,source_revision=1,
        role={'title':'AI Engineer','seniority':'junior','location':'Kuala Lumpur','employment_type':'full_time','work_mode':'hybrid'},
        experience_min=0,experience_max=2,currency='MYR',period='month',as_of='2026-12-07',
        queries=['AI Engineer salary jobs','AI Engineer salary survey'],min_sources=2,model='test',base_url='https://dashscope-intl.aliyuncs.com/compatible-mode/v1',
        timeout_seconds=20,repair_attempts=1,temperature=.1,max_tokens=8000)
    return ResearchSnapshot.model_validate({**values,**changes})


def source_rows():
    return [PublicSource(source_id='source-1',url='https://a.example/jobs',title='Job advertisement',
        excerpt='Junior AI Engineer Kuala Lumpur 0-2 years. Base salary RM 4,000 to RM 6,000 per month.',retrieved_at='2026-12-07T00:00:00+00:00'),
        PublicSource(source_id='source-2',url='https://b.example/guide',title='Salary guide',
        excerpt='Junior AI Engineer Kuala Lumpur 0-2 years. Base salary MYR 60,000 to MYR 84,000 per year.',retrieved_at='2026-12-07T00:00:00+00:00')]


def interpretation():
    return Interpretation.model_validate({'evidence':[
        {'source_id':'source-1','minimum':'4000','maximum':'6000','currency':'MYR','period':'month','basis':'base','comparable':True,'reason':'Matches stated junior role and experience.','quote':source_rows()[0].excerpt},
        {'source_id':'source-2','minimum':'60000','maximum':'84000','currency':'MYR','period':'year','basis':'base','comparable':True,'reason':'Matches role and location.','quote':source_rows()[1].excerpt}],
        'summary':'Comparable public excerpts provide base-pay ranges.','limitations':['Only search excerpts were available.']})


def test_normalisation_medians_and_band_conflict():
    result=calculate(interpretation(),source_rows(),snapshot(internal_min=Decimal('4600'),internal_max=Decimal('6400')))
    assert (result['minimum'],result['maximum'],result['sample_count'])==(4500,6500,2)
    assert result['internal_band_conflict'] and result['included'][1]['minimum']=='5000.00'


def test_missing_basis_and_same_publisher_never_inflate_range():
    value=interpretation();value.evidence[1].basis='unspecified'
    result=calculate(value,source_rows(),snapshot())
    assert result['status']=='insufficient_evidence' and result['minimum'] is None
    assert result['excluded'][0]['reason']=='base_salary_not_explicit'
    rows=source_rows();rows[1].url='https://a.example/another'
    assert calculate(interpretation(),rows,snapshot())['sample_count']==1


@pytest.mark.parametrize('field,value', [('source_id','invented'),('minimum',Decimal('4500')),('period','month'),('currency','USD')])
def test_fabricated_evidence_rejected(field,value):
    output=interpretation();setattr(output.evidence[1],field,value)
    with pytest.raises(ValueError):validate_evidence(output,source_rows())


def test_tavily_only_basic_no_implicit_upgrade():
    seen=[]
    def respond(req):
        seen.append(json.loads(req.content));return httpx.Response(200,json={'results':[],'usage':{'credits':1}})
    ctx=SimpleNamespace(check=lambda:None,deadline=time.monotonic()+20)
    assert TavilySearch(Settings(_env_file=None,tavily_api_key='synthetic'),transport=httpx.MockTransport(respond)).invoke('public role salary',ctx)['results']==[]
    assert seen[0]['search_depth']=='basic' and not seen[0]['auto_parameters']
    assert not seen[0]['include_answer'] and not seen[0]['include_raw_content']


@pytest.mark.parametrize('status,code,retry',[(401,'research_configuration',False),(429,'research_temporary',True),(432,'research_budget',False),(500,'research_temporary',True)])
def test_search_errors_safe(status,code,retry):
    ctx=SimpleNamespace(check=lambda:None,deadline=time.monotonic()+20)
    tool=TavilySearch(Settings(_env_file=None,tavily_api_key='synthetic'),transport=httpx.MockTransport(lambda r:httpx.Response(status,text='SECRET')))
    with pytest.raises(SearchError) as caught:tool.invoke('public query',ctx)
    assert caught.value.code==code and caught.value.retry==retry and 'SECRET' not in str(caught.value)


def test_public_urls_only():
    for url in ('http://example.com','https://127.0.0.1','https://169.254.169.254','https://user:pw@example.com','https://localhost','https://a.local'):
        assert public_url(url) is None
    assert sources({'results':[{'url':'https://example.com','title':'A','content':'Text'}]},'today')[0]['excerpt']=='Text'


def test_agent_uses_allowed_search_then_model_and_empty_sources_skip_model():
    queries=[];messages=[]
    class Provider:
        def request_tools(self, snapshot, *args): return tool_plan(snapshot)
        def generate(self,snapshot,m,context):messages.extend(m);return interpretation().model_dump_json()
    rows=source_rows()
    def search(query,number):
        queries.append(query);return [rows[number-1].model_dump(exclude={'source_id','evidence_kind'})]
    ctx=SimpleNamespace(check=lambda:None)
    result=run(ctx,snapshot(internal_min=Decimal('1'),internal_max=Decimal('2')),search=search,provider=Provider())
    assert len(queries)==2 and result['calculation']['minimum']==4500
    assert 'internal_min' not in str(messages)
    assert sum(isinstance(message, ToolMessage) for message in messages)==2
    assert run(ctx,snapshot(),search=lambda *_:[],provider=Provider())['calculation']['status']=='insufficient_evidence'


def test_request_requires_confirmation_and_ordered_experience():
    with pytest.raises(ValidationError):ResearchRequest(revision=1,experience_min=0,experience_max=2)
    with pytest.raises(ValidationError):ResearchRequest(revision=1,experience_min=3,experience_max=2,public_search_confirmed=True)

@pytest.mark.parametrize("kind", ["unknown_tool", "changed_query", "duplicate_id", "extra_argument", "missing_call"])
def test_tool_plan_rejected_before_any_search(kind):
    calls=[]
    class Provider:
        def request_tools(self, snap, *args):
            message=tool_plan(snap)
            if kind=="unknown_tool": message.tool_calls[0]["name"]="other"
            elif kind=="changed_query": message.tool_calls[0]["args"]["query"]="Private alternate query"
            elif kind=="duplicate_id": message.tool_calls[1]["id"]=message.tool_calls[0]["id"]
            elif kind=="extra_argument": message.tool_calls[0]["args"]["secret"]="x"
            else: message.tool_calls.pop()
            return message
    from app.agents.model_client import ProviderError
    with pytest.raises(ProviderError):
        run(SimpleNamespace(check=lambda:None), snapshot(), provider=Provider(), search=lambda *args:calls.append(args))
    assert calls==[]
