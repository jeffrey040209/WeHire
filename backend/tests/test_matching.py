"""Mocked matching and deterministic scoring; no paid provider calls."""
import json
from decimal import Decimal
from types import SimpleNamespace
from copy import deepcopy
import pytest
from pydantic import ValidationError
from app.schemas.matching import MatchingSnapshot, MatchingOutput, validate_support
from app.services.scoring import calculate
from app.agents import matching
from app.agents.model_client import ProviderError


def snapshot(**changes):
    data=dict(application_id=1,document_id=1,document_version=1,extraction_id=1,configuration_id=1,source_revision=1,
        criteria=[dict(criterion_id=n,name=f'Skill {n}',description='Implement APIs',weight=w,
            anchors=[dict(rating=v,description=f'Observable level {v}') for v in range(5)]) for n,w in [(1,'33.33'),(2,'66.67')]],
        evidence=[dict(evidence_id=1,category='skills',fields={'name':'Python'},citations=[{'source_id':1}])],
        sources=[dict(source_id=1,segment_key='s000001',location='pdf/page/1',text='Python developer building APIs.')],
        model='configured-model',base_url='https://dashscope-intl.aliyuncs.com/compatible-mode/v1',timeout_seconds=10,repair_attempts=1)
    return MatchingSnapshot(**{**data,**changes})


def output(unknown=False):
    return {'criteria':[dict(criterion_id=n,state='unknown' if unknown and n==2 else 'assessed',
        rating=None if unknown and n==2 else 1,explanation='Evidence supports basic API implementation.',
        citations=[] if unknown and n==2 else [dict(evidence_id=1,source_id=1,quote='Python developer')]) for n in [1,2]]}


def test_rounding_partial_final_and_zero():
    final=calculate(snapshot(),MatchingOutput.model_validate(output()))
    assert [c['points'] for c in final['criteria']]==['8.33','16.67']
    assert final['final_total']=='25.00' and final['status']=='complete'
    partial=calculate(snapshot(),MatchingOutput.model_validate(output(True)))
    assert partial['earned_points']=='8.33' and partial['final_total'] is None
    assert partial['assessed_weight']=='33.33' and partial['unresolved_weight']=='66.67'
    assert partial['criteria'][1]['points'] is None
    data=output();data['criteria'][0]['rating']=0
    assert calculate(snapshot(),MatchingOutput.model_validate(data))['criteria'][0]['points']=='0.00'
    s=snapshot();s.criteria[0].weight=Decimal(0);s.criteria[1].weight=Decimal(100)
    data['criteria'][0].update(state='unknown',rating=None,citations=[])
    assert calculate(s,MatchingOutput.model_validate(data))['final_total'] is None

@pytest.mark.parametrize('kind',['missing','duplicate','invented','quote','source','evidence','mismatch'])
def test_invalid_references_and_coverage(kind):
    data=output();s=snapshot()
    if kind=='missing':data['criteria'].pop()
    if kind=='duplicate':data['criteria'][1]['criterion_id']=1
    if kind=='invented':data['criteria'][1]['criterion_id']=999
    if kind=='quote':data['criteria'][0]['citations'][0]['quote']='Invented quote'
    if kind=='source':data['criteria'][0]['citations'][0]['source_id']=999
    if kind=='evidence':data['criteria'][0]['citations'][0]['evidence_id']=999
    if kind=='mismatch':s.evidence[0].citations=[]
    with pytest.raises(ValueError):validate_support(MatchingOutput.model_validate(data),s)

@pytest.mark.parametrize('update',[{'rating':5},{'rating':True},{'rating':None},{'citations':[]},{'state':'unknown','rating':0},{'points':100}])
def test_strict_ratings_and_no_model_points(update):
    data=output();data['criteria'][0].update(update)
    with pytest.raises(ValidationError):MatchingOutput.model_validate(data)


def test_agent_repairs_prompt_and_feedback():
    provider=SimpleNamespace(messages=[]);values=iter([{},output(True)])
    def generate(s,m,c):provider.messages.append(deepcopy(m));return json.dumps(next(values))
    provider.generate=generate
    result=matching.run(SimpleNamespace(check=lambda:None),snapshot(),provider=provider)
    assert result['model_calls']==2
    assert 'Observable level 4' in provider.messages[0][1]['content']
    assert 'missing' in provider.messages[1][-1]['content']
    assert 'Python developer' not in json.dumps(matching.safe_feedback(ValueError('Python developer')))
    provider.generate=lambda *args:'{}'
    with pytest.raises(ProviderError):matching.run(SimpleNamespace(check=lambda:None),snapshot(),provider=provider)
