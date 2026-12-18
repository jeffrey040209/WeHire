import json
from types import SimpleNamespace
import pytest
from test_matching import snapshot as matching_snapshot,output
from app.schemas.review import RecommendationSnapshot,Recommendation,validate_recommendation
from app.services.scoring import calculate
from app.schemas.matching import MatchingOutput
from app.agents import recommendation
from app.agents.model_client import ProviderError

def snapshot(state='met',zero=False,technical=False):
    s=matching_snapshot()
    return RecommendationSnapshot(**s.model_dump(),screening_result_id=1,role_context={'title':'Junior engineer','seniority':'junior'},
        calculation=calculate(s,MatchingOutput.model_validate(output(zero))),eligibility={'current':{'state':state}},technical_issue=technical)

def proposal(category='standard_review',zero=False):
    return {'category':category,'rationale':'Evidence supports normal review.','strengths':[{'explanation':'Python experience is cited.',
        'citations':[{'evidence_id':1,'source_id':1,'quote':'Python developer'}]}],
        'gaps':[{'criterion_id':2,'significance':'moderate','explanation':'No supporting evidence was found.'}] if zero else [],
        'lower_match_basis':[1] if category=='lower_match' else [],'human_review_required':True}

@pytest.mark.parametrize('category',['priority_review','standard_review','lower_match'])
def test_categories(category):validate_recommendation(Recommendation.model_validate(proposal(category)),snapshot())
@pytest.mark.parametrize('state',['unknown','not_met'])
def test_mandatory_precedence(state):
    with pytest.raises(ValueError):validate_recommendation(Recommendation.model_validate(proposal('priority_review')),snapshot(state))
    validate_recommendation(Recommendation.model_validate(proposal('requirement_check')),snapshot(state))

def test_zero_ratings_can_be_omitted_from_gaps_and_can_support_lower_match():
    p=proposal('lower_match',True);p['lower_match_basis']=[2]
    validate_recommendation(Recommendation.model_validate(p),snapshot(zero=True))
    validate_recommendation(Recommendation.model_validate(proposal()),snapshot(zero=True))
    s=snapshot();s.calculation['criteria'][0]['rating']=3
    with pytest.raises(ValueError,match='lower_match_basis_must_be_low_rated'):
        validate_recommendation(Recommendation.model_validate(proposal('lower_match')),s)
    p=proposal(zero=True);p['strengths'][0]['citations'][0]['quote']='fabricated'
    with pytest.raises(ValueError):validate_recommendation(Recommendation.model_validate(p),snapshot(zero=True))
    p=proposal();p['gaps']=[{'criterion_id':999,'significance':'minor','explanation':'unknown'}]
    with pytest.raises(ValueError):validate_recommendation(Recommendation.model_validate(p),snapshot())

def test_agent_single_attempt_and_technical_no_calls():
    class Provider:
        def generate(self,*args):return json.dumps(next(values))
    values=iter([proposal()]);result=recommendation.run(SimpleNamespace(check=lambda:None),snapshot(),provider=Provider())
    assert result['model_calls']==1
    assert recommendation.run(SimpleNamespace(),snapshot(technical=True),provider=object())['model_calls']==0
    values=iter([{},proposal()])
    with pytest.raises(Exception, match='invalid_model_output'):
        recommendation.run(SimpleNamespace(check=lambda:None),snapshot(),provider=Provider())
    assert next(values)==proposal()


def test_agent_keeps_only_moderate_and_significant_gaps():
    output = proposal(zero=True)
    output['gaps'].append({'criterion_id':1,'significance':'minor','explanation':'A small detail was not described.'})

    class Provider:
        def generate(self,*args):return json.dumps(output)

    result = recommendation.run(SimpleNamespace(check=lambda:None),snapshot(zero=True),provider=Provider())
    assert result['output']['gaps'] == output['gaps'][:1]


def test_no_mandatory_checks_and_full_score_not_lower_match():
    s=snapshot('no_mandatory_checks')
    validate_recommendation(Recommendation.model_validate(proposal('priority_review')),s)
    s.calculation['criteria'][0]['rating']=4
    with pytest.raises(ValueError):validate_recommendation(Recommendation.model_validate(proposal('lower_match')),s)

def test_shared_source_for_multiple_strengths():
    p=proposal();p['strengths'].append(dict(p['strengths'][0]))
    validate_recommendation(Recommendation.model_validate(p),snapshot())
