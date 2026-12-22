import json
from types import SimpleNamespace
import pytest
from test_matching import snapshot as matching_snapshot,output
from app.schemas.review import RecommendationSnapshot, Recommendation, supported_basis, validate_recommendation, Gap, Strength
from app.services.scoring import calculate
from app.schemas.matching import MatchingOutput
from app.agents import recommendation
from app.agents.model_client import ProviderError
from pydantic import ValidationError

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

def test_agent_one_retry_and_technical_no_calls():
    class Provider:
        def generate(self,*args):return json.dumps(next(values))
    values=iter([proposal()]);result=recommendation.run(SimpleNamespace(check=lambda:None),snapshot(),provider=Provider())
    assert result['model_calls']==1
    assert recommendation.run(SimpleNamespace(),snapshot(technical=True),provider=object())['model_calls']==0
    # An unusable reply gets one retry; a second unusable reply fails, with no third call.
    values=iter([{},proposal()])
    assert recommendation.run(SimpleNamespace(check=lambda:None),snapshot(),provider=Provider())['model_calls']==2
    values=iter([{},[{"id":"criterion-1"}],proposal()])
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


def test_agent_drops_unsupported_lower_match_basis():
    s = snapshot(zero=True);s.calculation['criteria'][0]['rating'] = 3
    output = proposal('lower_match', True)
    output['lower_match_basis'] = [1, 2]

    class Provider:
        def generate(self,*args):return json.dumps(output)

    result = recommendation.run(SimpleNamespace(check=lambda:None),s,provider=Provider())
    assert result['output']['lower_match_basis'] == [2]
    # No low-rated criterion supports a lower match: it becomes a standard review instead of failing.
    output['lower_match_basis'] = [1]
    result = recommendation.run(SimpleNamespace(check=lambda:None),s,provider=Provider())
    assert result['model_calls'] == 1 and result['output']['category'] == 'standard_review' and result['output']['lower_match_basis'] == []


def test_supported_basis_edge_cases():
    s = snapshot(zero=True)
    p = proposal('lower_match', True)
    p['lower_match_basis'] = [2, 2, 1, 999]  # duplicate, rated 1, unknown ID
    assert supported_basis(Recommendation.model_validate(p), s) == [2, 1]
    s.calculation['criteria'][1]['state'] = 'unresolved'
    p['lower_match_basis'] = [2]
    assert supported_basis(Recommendation.model_validate(p), s) == []
    p = proposal('standard_review')
    p['lower_match_basis'] = [1]
    assert supported_basis(Recommendation.model_validate(p), snapshot()) == []


def test_unrequested_keys_on_strengths_and_gaps_are_dropped():
    gap = Gap.model_validate({"criterion_id": 1, "significance": "moderate", "explanation": "Limited SQL.", "note": "extra"})
    assert not hasattr(gap, "note") and "note" not in gap.model_dump()
    strength = Strength.model_validate({"explanation": "Built APIs.", "citations": [{"evidence_id": 1, "source_id": 1, "quote": "Built APIs"}], "score": 3})
    assert "score" not in strength.model_dump()
    schema = Recommendation.model_json_schema()["$defs"]
    assert schema["Gap"]["additionalProperties"] is False and schema["Strength"]["additionalProperties"] is False
    reply = Recommendation.model_validate({"category": "Standard Review", "rationale": "x", "strengths": [], "gaps": [],
        "human_review_required": False, "confidence": 0.9})
    assert reply.category == "standard_review" and reply.human_review_required is True and "confidence" not in reply.model_dump()
    assert Recommendation.model_json_schema()["additionalProperties"] is False  # the model is still told not to add keys


def test_misquoted_strength_keeps_the_strength_with_the_fact_s_real_quote():
    class Provider:
        def generate(self,*args):return json.dumps(reply)
    good={'explanation':'Python experience is cited.','citations':[{'evidence_id':1,'source_id':1,'quote':'Python developer'}]}
    invented={'explanation':'Led a team.','citations':[{'evidence_id':1,'source_id':1,'quote':'Led a team of twelve engineers'}]}
    nowhere={'explanation':'Unknown work.','citations':[{'evidence_id':99,'source_id':1,'quote':'Python developer'}]}
    # A quote not in the resume is replaced with the cited fact's verified quote, so the strength stays.
    extracted=snapshot();extracted.evidence[0].citations=[{'source_id':1,'quote':'Python developer building APIs.'}]
    reply={**proposal(),'strengths':[good,invented]}
    result=recommendation.run(SimpleNamespace(check=lambda:None),extracted,provider=Provider())
    strengths=result['output']['strengths']
    assert [s['explanation'] for s in strengths]==['Python experience is cited.','Led a team.']
    assert [c['quote'] for s in strengths for c in s['citations']]==['Python developer','Python developer building APIs.']
    # With no verified quote on the fact to swap in, the misquoted citation goes rather than show invented text.
    result=recommendation.run(SimpleNamespace(check=lambda:None),snapshot(),provider=Provider())
    assert [s['explanation'] for s in result['output']['strengths']]==['Python experience is cited.']
    # A citation to a fact the snapshot does not have is removed with its strength; the rest stays.
    reply={**proposal(),'strengths':[good,nowhere]}
    result=recommendation.run(SimpleNamespace(check=lambda:None),snapshot(),provider=Provider())
    assert [s['explanation'] for s in result['output']['strengths']]==['Python experience is cited.']
    # A strength keeps its real citations when another one points nowhere.
    reply={**proposal(),'strengths':[{**good,'citations':good['citations']+nowhere['citations']}]}
    result=recommendation.run(SimpleNamespace(check=lambda:None),snapshot(),provider=Provider())
    assert [c['evidence_id'] for c in result['output']['strengths'][0]['citations']]==[1]
    # Every strength citing evidence that does not exist: the reply is invented and fails.
    reply={**proposal(),'strengths':[nowhere]}
    with pytest.raises(ProviderError, match='invalid_model_output'):
        recommendation.run(SimpleNamespace(check=lambda:None),snapshot(),provider=Provider())
