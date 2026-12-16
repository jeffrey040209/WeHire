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
from app.schemas.salary import ResearchSnapshot, PublicSource, Interpretation, ResearchRequest, ResearchReview
from app.services.salary_scoring import calculate, validate_evidence
from app.agents.salary_research import run
from app.agents.model_client import ProviderError
from app.schemas.salary import SalaryProposal
from app.agents.salary_research import interpret
from app.services.salary import salary_reference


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
        'proposal':{'status':'proposal','minimum':'4700','maximum':'6800','currency':'MYR','period':'month',
            'source_ids':['source-1','source-2'],'rationale':'The role-aligned annual guide supports a slightly higher range than the job advert.'},
        'summary':'Comparable public excerpts provide base-pay ranges.','limitations':['Only search excerpts were available.']})


def test_normalisation_medians_and_band_conflict():
    result=calculate(interpretation(),source_rows(),snapshot(internal_min=Decimal('4600'),internal_max=Decimal('6400')))
    assert (result['minimum'],result['maximum'],result['sample_count'])==(4700,6800,2)
    assert result['benchmark']['minimum']==4500 and result['benchmark']['maximum']==6500
    assert result['internal_band_conflict'] and result['included'][1]['minimum']=='5000.00'


def test_missing_basis_and_same_publisher_never_inflate_range():
    value=interpretation();value.evidence[1].basis='unspecified'
    result=calculate(value,source_rows(),snapshot())
    assert result['status']=='insufficient_evidence' and result['minimum'] is None
    assert result['excluded'][0]['reason']=='base_salary_not_explicit'
    rows=source_rows();rows[1].url='https://a.example/another'
    assert calculate(interpretation(),rows,snapshot())['sample_count']==1


@pytest.mark.parametrize('field,value,reason', [('source_id','invented','unknown_source'),('minimum',Decimal('4500'),'amount_not_in_quote'),
    ('period','unspecified','period_not_stated'),('currency','USD','different_currency_no_fx'),
    ('quote','Senior salary RM 9,000 per month','quote_not_in_source'),('minimum',Decimal('90000'),'reversed_range')])
def test_unsupported_figure_is_excluded_without_failing_the_research(field,value,reason):
    output=interpretation();setattr(output.evidence[1],field,value)
    assert validate_evidence(output,source_rows()) is output
    result=calculate(output,source_rows(),snapshot())
    # The bad row is excluded with a reason; the supported row is still kept as a sample.
    assert result['excluded']==[{'source_id':output.evidence[1].source_id,'reason':reason}]
    assert result['sample_count']==1 and result['included'][0]['source_id']=='source-1'


@pytest.mark.parametrize('excerpt,minimum,maximum,period', [
    ('Software Engineer Kuala Lumpur salary: RM4,000 \u2013 RM6,000/mth', 4000, 6000, 'month'),
    ('AI Engineer gaji RM 3.5k - 5k sebulan', 3500, 5000, 'month'),
    ('Average salary for AI Engineer: MYR 4500 - 6500 a month', 4500, 6500, 'month'),
    ('Junior engineer base pay RM60,000 to RM84,000 p.a.', 60000, 84000, 'year'),
])
def test_common_salary_wording_is_accepted(excerpt,minimum,maximum,period):
    rows=[PublicSource(source_id='source-1',url='https://c.example/x',title='Salary data',excerpt=excerpt,retrieved_at='2026-12-07T00:00:00+00:00')]
    output=Interpretation.model_validate({'evidence':[{'source_id':'source-1','minimum':str(minimum),'maximum':str(maximum),
        'currency':'MYR','period':period,'basis':'base','comparable':True,'reason':'Comparable.','quote':excerpt.replace('\u2013','-')}],
        'summary':'One source.'})
    assert calculate(output,rows,snapshot(period=period))['excluded']==[]


def test_period_from_other_part_of_excerpt_and_years_of_experience_is_not_a_period():
    excerpt='AI Engineer salaries in Malaysia (per month). Range RM 4,000 - RM 6,000 for 0-2 years experience.'
    rows=[PublicSource(source_id='source-1',url='https://c.example/x',title='Salary data',excerpt=excerpt,retrieved_at='2026-12-07T00:00:00+00:00')]
    row={'source_id':'source-1','minimum':'4000','maximum':'6000','currency':'MYR','period':'month','basis':'base',
         'comparable':True,'reason':'Comparable.','quote':'Range RM 4,000 - RM 6,000'}
    assert calculate(Interpretation.model_validate({'evidence':[row],'summary':'s'}),rows,snapshot())['sample_count']==1
    yearly={**row,'period':'year'}
    result=calculate(Interpretation.model_validate({'evidence':[yearly],'summary':'s'}),rows,snapshot())
    # Semantic period interpretation belongs to the LLM, not a backend keyword matcher.
    assert result['excluded']==[] and result['sample_count']==1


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
    assert len(queries)==2 and result['calculation']['minimum']==4700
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
    with pytest.raises(ProviderError):
        run(SimpleNamespace(check=lambda:None), snapshot(), provider=Provider(), search=lambda *args:calls.append(args))
    assert calls==[]


def test_request_43_shape_one_unstated_period_does_not_fail_and_schema_repair_names_the_row():
    rows=source_rows()
    rows[1]=rows[1].model_copy(update={'excerpt':'Junior AI Engineer Kuala Lumpur. Salary RM 4,500 - RM 6,500.'})
    guessed=interpretation().model_dump(mode='json')
    guessed['proposal'].update(status='insufficient_evidence',minimum=None,maximum=None,source_ids=[])
    guessed['evidence'][1].update(minimum='4500',maximum='6500',period='unspecified',quote='Salary RM 4,500 - RM 6,500.')
    broken={**guessed,'evidence':[{**guessed['evidence'][0],'period':'weekly'},guessed['evidence'][1]]}
    outputs=iter([json.dumps(guessed)]);calls=[]
    class Provider:
        def request_tools(self, snapshot, *args): return tool_plan(snapshot)
        def generate(self,snapshot,m,context):calls.append(m);return next(outputs)
    search=lambda query,number:[rows[number-1].model_dump(exclude={'source_id','evidence_kind'})]
    result=run(SimpleNamespace(check=lambda:None),snapshot(),search=search,provider=Provider())
    assert len(calls)==1
    # The model-reported unknown period is excluded for that source only; research completes.
    calc=result['calculation']
    assert calc['excluded']==[{'source_id':'source-2','reason':'period_not_stated'}] and calc['sample_count']==1
    assert calc['status']=='insufficient_evidence'


@pytest.mark.parametrize('change,code,fails', [
    ({'source_ids':['source-1','invented']}, 'unsupported_proposal_source', False),
    ({'source_ids':['source-1']}, 'insufficient_proposal_sources', False),
    ({'currency':'USD'}, 'proposal_unit_mismatch', True),
    ({'period':'year'}, 'proposal_unit_mismatch', True),
])
def test_ai_proposal_must_reference_accepted_samples_in_requested_units(change,code,fails):
    value=interpretation()
    value.proposal=SalaryProposal.model_validate({**value.proposal.model_dump(),**change})
    if fails:
        with pytest.raises(ValueError,match=code):validate_evidence(value,source_rows(),snapshot())
    else:  # Citation problems reject the proposal only; the research and its evidence are kept.
        assert validate_evidence(value,source_rows(),snapshot()) is value
    result=calculate(value,source_rows(),snapshot())
    assert result['minimum'] is None and result['proposal_issue']==code


def test_rejected_citations_are_named_with_value_free_reasons():
    from app.agents.salary_research import feedback
    from app.services.llm_calls import safe_validation_errors
    from app.services.salary_scoring import ProposalSourceError, rejected_citations
    value=interpretation()
    value.evidence[1]=value.evidence[1].model_copy(update={'comparable':False})
    value.proposal=SalaryProposal.model_validate({**value.proposal.model_dump(),'source_ids':['source-1','source-2','invented']})
    checked=calculate(value,source_rows(),snapshot())
    assert checked['status']=='insufficient_evidence' and checked['minimum'] is None
    assert checked['rejected_citations']==[{'source_id':'source-2','reason':'not_comparable'},{'source_id':'invented','reason':'cited_without_evidence'}]
    rejected=rejected_citations(value,checked)
    assert rejected==[(1,'not_comparable'),(2,'cited_without_evidence')]
    stored=safe_validation_errors(feedback(ProposalSourceError('unsupported_proposal_source',rejected)))
    assert stored==[{'type':'unsupported_proposal_source'},
        {'type':'not_comparable','path':['proposal','source_ids',1]},
        {'type':'cited_without_evidence','path':['proposal','source_ids',2]}]


def test_ai_can_decline_despite_available_benchmark_and_legacy_does_not_become_ai_proposal():
    value=interpretation()
    value.proposal=value.proposal.model_copy(update={'status':'insufficient_evidence','minimum':None,'maximum':None})
    assert calculate(value,source_rows(),snapshot())['status']=='insufficient_evidence'
    assert calculate(value,source_rows(),snapshot())['benchmark']['minimum']==4500
    value.proposal=None
    with pytest.raises(ValueError,match='missing_salary_proposal'):validate_evidence(value,source_rows(),snapshot())
    assert calculate(value,source_rows(),snapshot())['minimum'] is None
    # Historical JSON remains readable, but no model-generated range is fabricated.
    assert Interpretation.model_validate(value.model_dump(exclude={'proposal'})).proposal is None


@pytest.mark.parametrize('change', [
    {'minimum':'8000','maximum':'7000'}, {'minimum':'0'},
    {'source_ids':['source-1','source-1']}, {'rationale':''},
    {'status':'insufficient_evidence'},
])
def test_proposal_contract_rejects_invalid_ranges_and_missing_reasoning(change):
    with pytest.raises(ValidationError):SalaryProposal.model_validate({**interpretation().proposal.model_dump(),**change})


def test_invalid_citation_rejects_the_proposal_without_a_repair_call_or_failed_research():
    value=interpretation().model_dump(mode='json');value['proposal']['source_ids']=['invented','source-1']
    messages=[]
    class Provider:
        def generate(self,snapshot,data,context):messages.append(data);return json.dumps(value)
    result=interpret(SimpleNamespace(check=lambda:None),snapshot(),source_rows(),provider=Provider())
    assert len(messages)==1
    checked=calculate(result,source_rows(),snapshot())
    assert checked['proposal_issue']=='unsupported_proposal_source' and checked['minimum'] is None and checked['sample_count']==2


@pytest.mark.parametrize('excerpt', [
    'Full time role in Kuala Lumpur. RM 6,000 – RM 6,500 per month. Junior AI Engineer.',
    'Compensation information: 6000–6500. Monthly amounts in Malaysian ringgit.',
    'RM6000–RM6500 monthly. A separate discretionary bonus may also be available.',
])
def test_llm_base_pay_classification_is_not_overruled_by_keyword_search(excerpt):
    rows=source_rows()
    rows[0]=rows[0].model_copy(update={'title':'Junior AI Engineer vacancy','excerpt':excerpt})
    value=interpretation()
    value.evidence[0]=value.evidence[0].model_copy(update={
        'minimum':Decimal('6000'),'maximum':Decimal('6500'),'quote':excerpt,
        'reason':'Advertised monthly base pay; any bonus is separate.'})
    result=calculate(value,rows,snapshot())
    assert result['excluded']==[] and result['sample_count']==2
    assert validate_evidence(value,rows,snapshot()) is value


def test_llm_role_mismatch_and_total_pay_still_excluded_by_structured_policy():
    value=interpretation();value.evidence[0].comparable=False
    assert calculate(value,source_rows(),snapshot())['excluded'][0]['reason']=='not_comparable'
    value=interpretation();value.evidence[0].basis='total'
    assert calculate(value,source_rows(),snapshot())['excluded'][0]['reason']=='base_salary_not_explicit'


def test_numeric_evidence_integrity_still_rejects_nonpositive_salary():
    value=interpretation();rows=source_rows()
    text='Advertised MYR 0–6000 per month.'
    rows[0]=rows[0].model_copy(update={'excerpt':text})
    value.evidence[0]=value.evidence[0].model_copy(update={'minimum':Decimal('0'),'maximum':Decimal('6000'),'quote':text})
    assert calculate(value,rows,snapshot())['excluded'][0]['reason']=='nonpositive_salary'


@pytest.mark.parametrize('values,expected', [
    ({}, (Decimal('4000'),Decimal('6000'))),
    ({'salary_min':None,'salary_max':None}, (None,None)),
    ({'salary_max':None}, (None,None)),
    ({'salary_currency':'USD'}, (None,None)),
    ({'salary_period':'year'}, (None,None)),
])
def test_comparison_uses_saved_role_salary_only_with_matching_units(values,expected):
    config=SimpleNamespace(**{'salary_min':Decimal('4000'),'salary_max':Decimal('6000'),
        'salary_currency':'MYR','salary_period':'month',**values})
    request=ResearchRequest(revision=1,public_search_confirmed=True,experience_min=0,experience_max=2)
    result=salary_reference(config,request)
    assert (result['internal_min'],result['internal_max'])==expected
    assert result['comparison_basis']==('saved_role_salary' if expected[0] is not None else None)


def test_retired_manual_band_fields_are_not_public_research_inputs():
    with pytest.raises(ValidationError):
        ResearchRequest(revision=1,public_search_confirmed=True,experience_min=0,experience_max=2,
            internal_min='1',internal_max='2')
    historical=snapshot(internal_min=Decimal('4000'),internal_max=Decimal('6000'))
    assert historical.internal_min==4000 and historical.comparison_basis is None


def test_salary_review_applies_directly_and_retires_separate_approval():
    assert ResearchReview(revision=1, action="apply", review_confirmed=True).reason == ""
    with pytest.raises(ValueError):
        ResearchReview(revision=1, action="approve", review_confirmed=True)


def test_request_490_shape_band_rows_and_amountless_row_do_not_fail_the_proposal():
    rows=source_rows()+[PublicSource(source_id='source-3',url='https://c.example/jobs',title='Job advert',
        excerpt='Data scientist role. 3-7 years of experience required.',retrieved_at='2026-12-07T00:00:00+00:00')]
    rows[0]=rows[0].model_copy(update={'excerpt':'Junior (0-2 years) RM 3,000 to RM 4,000 per month base. Junior AI Engineer Kuala Lumpur 0-2 years. Base salary RM 4,000 to RM 6,000 per month.'})
    output=interpretation().model_dump(mode='json')
    band={**output['evidence'][0],'minimum':'3000','maximum':'4000','comparable':False,'reason':'Lower band.','quote':'RM 3,000 to RM 4,000 per month'}
    amountless={'source_id':'source-3','minimum':0,'maximum':0,'currency':'MYR','period':'unspecified','basis':'unspecified',
        'comparable':False,'reason':'No salary stated.','quote':''}
    output['evidence']=[band,output['evidence'][0],output['evidence'][1],amountless]
    class Provider:
        def request_tools(self, snapshot, *args): return tool_plan(snapshot)
        def generate(self,snapshot,m,context): return json.dumps(output)
    result=interpret(SimpleNamespace(check=lambda:None),snapshot(),rows,provider=Provider())
    # The source's band row that does not fit is excluded, its matching row counts, the empty row is dropped.
    assert [e.source_id for e in result.evidence]==['source-1','source-1','source-2']
    calc=calculate(result,rows,snapshot())
    assert calc['proposal_issue'] is None and calc['sample_count']==2
    assert {'source_id':'source-1','reason':'not_comparable'} in calc['excluded']
    # A second comparable row from a source that already counts is still a duplicate.
    twice=result.model_copy(update={'evidence':[*result.evidence,result.evidence[1]]})
    assert {'source_id':'source-1','reason':'duplicate_source'} in calculate(twice,rows,snapshot())['excluded']
    # An amountless row the proposal cites is kept, so it still fails strictly.
    output['proposal']['source_ids']=['source-1','source-3']
    with pytest.raises(ProviderError):interpret(SimpleNamespace(check=lambda:None),snapshot(),rows,provider=Provider())


def test_request_505_shape_citing_own_excluded_row_keeps_research_without_a_range():
    output=interpretation().model_dump(mode='json')
    output['evidence'][1].update(basis='total',comparable=False,reason='Monthly gross, not base pay.')
    class Provider:
        def generate(self,snapshot,m,context): return json.dumps(output)
    result=interpret(SimpleNamespace(check=lambda:None),snapshot(),source_rows(),provider=Provider())
    checked=calculate(result,source_rows(),snapshot())
    assert checked['status']=='insufficient_evidence' and checked['minimum'] is None and checked['maximum'] is None
    assert checked['proposal_issue']=='unsupported_proposal_source' and checked['sample_count']==1
    assert checked['rejected_citations']==[{'source_id':'source-2','reason':'not_comparable'}]
