"""Mocked matching and deterministic scoring; no paid provider calls."""
import json
from decimal import Decimal
from types import SimpleNamespace
from copy import deepcopy
import pytest
from pydantic import ValidationError
from app.schemas.matching import MatchingSnapshot, MatchingOutput, validate_support, source_quotation
from app.services.scoring import calculate, rating_meaning
from app.agents import matching
from app.agents.model_client import ProviderError
from app.prompts.matching import SYSTEM_PROMPT, SYSTEM_PROMPT as matching_prompt
from app.prompts.quality_validation import SYSTEM_PROMPT as quality_prompt
from app.prompts.recommendation import SYSTEM_PROMPT as recommendation_prompt, DEFINITIONS


def snapshot(**changes):
    data=dict(application_id=1,document_id=1,document_version=1,extraction_id=1,configuration_id=1,source_revision=1,
        criteria=[dict(criterion_id=n,name=f'Skill {n}',description='Implement APIs',weight=w,
            anchors=[dict(rating=v,description=f'Observable level {v}') for v in range(5)]) for n,w in [(1,'33.33'),(2,'66.67')]],
        evidence=[dict(evidence_id=1,category='skills',fields={'name':'Python'},citations=[{'source_id':1}])],
        sources=[dict(source_id=1,segment_key='s000001',location='pdf/page/1',text='Python developer building APIs.')],
        model='configured-model',base_url='https://dashscope-intl.aliyuncs.com/compatible-mode/v1',timeout_seconds=10,repair_attempts=1)
    return MatchingSnapshot(**{**data,**changes})


def output(zero=False):
    """zero=True rates criterion 2 as 0/4 with no supporting evidence (no citations)."""
    return {'criteria':[dict(criterion_id=n,state='assessed',
        rating=0 if zero and n==2 else 1,explanation='Evidence supports basic API implementation.',
        citations=[] if zero and n==2 else [dict(evidence_id=1,source_id=1,quote='Python developer')]) for n in [1,2]]}


def test_rounding_final_and_zero_for_missing_evidence():
    final=calculate(snapshot(),MatchingOutput.model_validate(output()))
    assert [c['points'] for c in final['criteria']]==['8.33','16.67']
    assert final['final_total']=='25.00' and final['status']=='complete'
    zero=calculate(snapshot(),MatchingOutput.model_validate(output(True)))
    assert zero['status']=='complete' and zero['final_total']=='8.33'
    assert zero['assessed_weight']=='100.00' and zero['unresolved_weight']=='0.00'
    assert zero['criteria'][1]['points']=='0.00' and zero['criteria'][1]['citations']==[]


def test_half_step_ratings_score_exactly_and_whole_ratings_stay_integers():
    data=output();data['criteria'][0]['rating']=2.5;data['criteria'][1]['rating']=3.5
    parsed=MatchingOutput.model_validate(data)
    final=calculate(snapshot(),parsed)
    # 33.33 x 2.5 / 4 = 20.83125 and 66.67 x 3.5 / 4 = 58.33625, each rounded half-up to 2 places.
    assert [c['points'] for c in final['criteria']]==['20.83','58.34'] and final['final_total']=='79.17'
    assert [c['rating'] for c in final['criteria']]==[2.5,3.5]
    # Whole ratings are stored as 3, not 3.0, exactly like results saved before half steps.
    whole=MatchingOutput.model_validate(output()).model_dump(mode='json')
    assert [c['rating'] for c in whole['criteria']]==[1,1] and '"rating":1,' in json.dumps(whole,separators=(',',':'))


def test_half_rating_meaning_is_built_from_the_neighbouring_anchors():
    anchors=[{'rating':v,'description':f'Level {v} text.'} for v in range(5)]
    assert rating_meaning(anchors,3)=='Level 3 text.' and rating_meaning(anchors,3.0)=='Level 3 text.'
    assert rating_meaning(anchors,3.5)=='Meets level 3: Level 3 text. Partly level 4: Level 4 text.'
    assert rating_meaning(anchors,0.5).startswith('Meets level 0: Level 0 text. Partly level 1')
    assert rating_meaning(anchors,None) is None and rating_meaning([],2.5) is None


def test_matching_prompt_explains_half_steps():
    assert 'steps of 0.5' in SYSTEM_PROMPT and 'fully meets anchor x' in SYSTEM_PROMPT
    assert 'multipleOf' in json.dumps(MatchingOutput.model_json_schema())


def test_prompts_credit_used_and_alternative_technologies_consistently():
    # Experience answers: internships count, and up to 6 months short of the required time is accepted.
    assert 'internships). Projects of any kind' in quality_prompt and 'never add their dates' in quality_prompt and 'required time minus 6 months' in quality_prompt
    assert '2.5 years supports a 3 year minimum' in quality_prompt
    assert 'up to 6 months short of the required' in matching_prompt
    assert 'fully supports a 1 year minimum' in quality_prompt
    assert 'routine skills that' in matching_prompt and 'alternative and equivalent technologies' in matching_prompt
    assert 'only listed as a' in matching_prompt and 'at most 1' in matching_prompt and 'up to 2' in matching_prompt
    assert 'Rate a criterion 0 only when nothing in the resume relates to it' in matching_prompt
    # The reviewer applies the same standard, so it does not push ratings back down.
    assert 'same evidence standard the screening uses' in quality_prompt and 'alternative or equivalent' in quality_prompt
    # The recommendation treats inferred or alternative-tool credit as partial alignment, not a gap.
    assert 'partial alignment, not missing evidence' in recommendation_prompt and 'never as no evidence' in recommendation_prompt
    assert 'rated at or below 1' in recommendation_prompt and 'at or below 1' in DEFINITIONS['lower_match']


def test_role_level_defaults_keep_old_snapshots_valid():
    assert snapshot().seniority=='' and snapshot().min_experience_years is None
    s=snapshot(seniority='senior',min_experience_years=3)
    seen={}
    class Provider:
        def generate(self,snap,messages,context):seen['prompt']=messages[1]['content'];return json.dumps(output())
    matching.run(SimpleNamespace(check=lambda:None),s,provider=Provider())
    assert 'Role level: "senior"' in seen['prompt'] and 'experience (years): 3' in seen['prompt']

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

@pytest.mark.parametrize('update',[{'rating':5},{'rating':True},{'rating':None},{'citations':[]},{'state':'unknown','rating':0},{'state':'unknown'},
    {'rating':4.5},{'rating':'high'},{'rating':0.5,'citations':[]}])
def test_strict_ratings_and_no_model_points(update):
    data=output();data['criteria'][0].update(update)
    with pytest.raises(ValidationError):MatchingOutput.model_validate(data)


@pytest.mark.parametrize('update,rating',[({'points':100},None),({'rating':2.25},2),({'rating':3.9},3.5),({'rating':'3'},3),
    ({'criterion_id':'1'},None)])
def test_harmless_reply_slips_are_read_not_rejected(update,rating):
    """An extra key (model points are never read), a rating between half steps (rounded down, never up) or a
    number written as a string."""
    data=output();data['criteria'][0].update(update)
    parsed=MatchingOutput.model_validate_json(json.dumps(data)).criteria[0]
    assert parsed.criterion_id==1 and not hasattr(parsed,'points')
    if rating is not None:assert parsed.rating==rating


def test_agent_repairs_prompt_and_feedback():
    provider=SimpleNamespace(messages=[])
    def generate(s,m,c):provider.messages.append(deepcopy(m));return '{}'
    provider.generate=generate
    with pytest.raises(ProviderError):matching.run(SimpleNamespace(check=lambda:None),snapshot(),provider=provider)
    # One retry with the problems (no values), then the job fails; there is no third call.
    assert len(provider.messages)==2 and provider.messages[1][:2]==provider.messages[0]
    assert len(provider.messages[1])==3 and provider.messages[1][2]['role']=='user' and 'criteria' in provider.messages[1][2]['content']
    assert 'Observable level 4' in provider.messages[0][1]['content']
    assert 'Python developer' not in json.dumps(matching.safe_feedback(ValueError('Python developer')))


@pytest.mark.parametrize("source,quote,literal", [
    ("Python\ndeveloper building APIs.", "Python developer", "Python\ndeveloper"),
    ("Python developer building APIs.", "Python\ndeveloper", "Python developer"),
    ("Python\t developer building APIs.", "Python developer", "Python\t developer"),
    ("Python\u00a0developer building APIs.", "Python developer", "Python\u00a0developer"),
    ("Python developer building APIs.", "  Python developer  ", "Python developer"),
    ("Python developer 2019 – 2023.", "Python developer 2019 - 2023", "Python developer 2019 – 2023"),
    ("Python developer — APIs.", "Python developer - APIs", "Python developer — APIs"),
    ("Python developer’s APIs.", "Python developer's APIs", "Python developer’s APIs"),
    ("Python developer\n• Docker builds.", "Python developer Docker", "Python developer\n• Docker"),
    ("Python developer • Docker builds.", "Python developer • Docker", "Python developer • Docker"),
])
def test_layout_only_citations_persist_literal_source_span(source, quote, literal):
    s = snapshot(sources=[dict(source_id=1, segment_key="s000001", location="pdf/page/1", text=source)])
    data = output()
    for rating in data["criteria"]: rating["citations"][0]["quote"] = quote
    result = MatchingOutput.model_validate(data)
    calculation = calculate(s, result)
    assert calculation["final_total"] == "25.00"
    for rating in result.criteria:
        assert rating.citations[0].quote == literal
        assert rating.citations[0].quote in source
    assert validate_support(result, s) is result  # canonicalization is idempotent


@pytest.mark.parametrize("quote", [
    "Python engineer", "python developer", "Python-developer", "Pythondeveloper",
    "Python ... developer", "Python developer building APIs!", "Python developer with testing experience",
    "Python\u2013developer", "Python developer \u2022 building", "\u201cPython developer\u201d",
])
def test_citation_layout_handling_never_accepts_changed_claims(quote):
    data = output(); data["criteria"][0]["citations"][0]["quote"] = quote
    with pytest.raises(ValueError, match="unsupported_quotation"):
        validate_support(MatchingOutput.model_validate(data), snapshot())


def test_layout_equivalent_duplicate_citations_are_rejected():
    data = output()
    data["criteria"][0]["citations"].append(dict(evidence_id=1, source_id=1, quote="Python\ndeveloper"))
    with pytest.raises(ValueError, match="duplicate_citation"):
        validate_support(MatchingOutput.model_validate(data), snapshot())


def test_layout_resolver_cannot_expand_a_quote_beyond_its_bound():
    with pytest.raises(ValueError, match="unsupported_quotation"):
        source_quotation("Python developer", "Python" + " "*4000 + "developer")


def test_matching_prompt_instructs_verbatim_short_excerpts_without_repairs():
    seen = []
    class Provider:
        def generate(self, s, messages, context):
            seen.append(messages)
            return json.dumps(output())
    matching.run(SimpleNamespace(check=lambda:None), snapshot(), provider=Provider())
    assert len(seen) == 1
    assert "Copy each quote directly" in seen[0][0]["content"]
    assert "Do not paraphrase" in seen[0][0]["content"]


def test_matching_request_seeds_every_approved_id_and_name():
    s = snapshot()
    s.criteria[0].criterion_id, s.criteria[0].name = 165, "Spreadsheet analysis"
    s.criteria[1].criterion_id, s.criteria[1].name = 169, "Documentation"
    model_output = output(zero=True)
    model_output["criteria"][0]["criterion_id"] = 165
    model_output["criteria"][1].update(
        criterion_id=169, explanation="No documentation evidence was found."
    )

    class Provider:
        def generate(self, snapshot, messages, context):
            content = messages[1]["content"]
            template = json.loads(
                content.rsplit("Response template for the approved scorecard:\n", 1)[1].rsplit("\nNow write", 1)[0]
            )
            assert [(row["criterion_id"], row["criterion_name"]) for row in template["criteria"]] == [
                (165, "Spreadsheet analysis"),
                (169, "Documentation"),
            ]
            assert all(row["rating"] is None for row in template["criteria"])
            return json.dumps(model_output)

    result = matching.run(SimpleNamespace(check=lambda: None), s, provider=Provider())
    assert result["output"] == model_output


def test_matching_accepts_omitted_citations_for_zero_rating():
    data = output(zero=True)
    data["criteria"][1]["explanation"] = "No relevant evidence was found."
    del data["criteria"][1]["citations"]
    provider = SimpleNamespace(generate=lambda *args: json.dumps(data))

    result = matching.run(SimpleNamespace(check=lambda: None), snapshot(), provider=provider)

    assert result["model_calls"] == 1
    assert result["output"]["criteria"][1]["rating"] == 0
    assert result["output"]["criteria"][1]["citations"] == []


@pytest.mark.parametrize("rating", [0.5, 1])
def test_matching_rejects_omitted_citations_for_positive_ratings(rating):
    data = output()
    data["criteria"][1]["rating"] = rating
    del data["criteria"][1]["citations"]

    with pytest.raises(ValidationError, match="rating_requires_citations"):
        MatchingOutput.model_validate(data)


def test_matching_ignores_whitespace_only_citation_key():
    data = output()
    data["criteria"][1]["citations"][0]["          "] = 1
    provider = SimpleNamespace(generate=lambda *args: json.dumps(data))

    result = matching.run(SimpleNamespace(check=lambda: None), snapshot(), provider=provider)

    assert result["model_calls"] == 1
    assert result["output"] == output()


@pytest.mark.parametrize("update", [{"unexpected": 1}, {"quote": "Invented evidence"}])
def test_blank_or_extra_citation_keys_and_invented_quotes_never_reach_the_result(update):
    """Stray keys are ignored; an invented quote is replaced by the cited fact's verified resume quote."""
    data = output()
    data["criteria"][1]["citations"][0].update({"   ": 1, **update})
    provider = SimpleNamespace(generate=lambda *args: json.dumps(data))
    verified = snapshot(evidence=[dict(evidence_id=1, category="skills", fields={"name": "Python"},
        citations=[{"source_id": 1, "quote": "Python developer"}])])
    result = matching.run(SimpleNamespace(check=lambda: None), verified, provider=provider)
    cited = result["output"]["criteria"][1]["citations"][0]
    assert result["model_calls"] == 1 and set(cited) == {"evidence_id", "source_id", "quote"}
    assert cited["quote"] == "Python developer"


def test_a_rating_left_without_any_real_evidence_still_fails():
    """With no verified quote to fall back on, the invented one is dropped and the rating above 0 fails."""
    data = output(); data["criteria"][1]["citations"][0]["quote"] = "Invented evidence"
    provider = SimpleNamespace(generate=lambda *args: json.dumps(data))
    with pytest.raises(ProviderError) as failure:
        matching.run(SimpleNamespace(check=lambda: None), snapshot(), provider=provider)
    assert failure.value.calls == 2


def test_blank_citation_is_rejected_before_source_matching():
    data = output(); data["criteria"][0]["citations"][0]["quote"] = " "
    with pytest.raises(ValidationError): MatchingOutput.model_validate(data)


def test_rejected_quotation_logs_why_without_resume_text(caplog):
    data = output(); data["criteria"][0]["citations"][0]["quote"] = "PYTHON developer"
    with caplog.at_level("WARNING", logger="app.schemas.matching"), pytest.raises(ValueError, match="unsupported_quotation"):
        validate_support(MatchingOutput.model_validate(data), snapshot())
    logged = caplog.text
    assert "'differs_only_by_case_or_unicode': True" in logged and "'words': 2" in logged
    assert "PYTHON" not in logged and "developer" not in logged


def tidied_snapshot():
    """A PDF artifact ("sp") the extractor tidied out of its fields but the source still holds."""
    return snapshot(
        evidence=[dict(evidence_id=1, category='employment',
            fields={'description': 'Built agents coordinating manager, worker, auditing roles.'},
            citations=[{'source_id': 1, 'quote': 'Built agents coordinating manager, sp\nworker, auditing roles.'},
                       {'source_id': 1, 'quote': 'Python developer'}])],
        sources=[dict(source_id=1, segment_key='s000001', location='pdf/page/1',
            text='Python developer.\nBuilt agents coordinating manager, sp\nworker, auditing roles.')])


def test_quote_copied_from_tidied_fields_falls_back_to_the_facts_verified_citation():
    data = output()
    for rating in data['criteria']:
        rating['citations'][0]['quote'] = 'coordinating manager, worker, auditing roles'
    result = validate_support(MatchingOutput.model_validate(data), tidied_snapshot())
    for rating in result.criteria:
        assert rating.citations[0].quote == 'Built agents coordinating manager, sp\nworker, auditing roles.'


def test_two_tidied_quotes_on_one_fact_collapse_to_one_verified_citation():
    data = output()
    data['criteria'][0]['citations'] = [dict(evidence_id=1, source_id=1, quote=q) for q in
        ('coordinating manager, worker, auditing', 'manager, worker, auditing roles')]
    result = validate_support(MatchingOutput.model_validate(data), tidied_snapshot())
    assert len(result.criteria[0].citations) == 1


@pytest.mark.parametrize('quote', [
    'coordinating manager, worker, auditing, testing roles',  # not in the fields either
    'Built agents coordinating manager worker',  # fields wording altered
])
def test_fallback_never_accepts_text_absent_from_the_cited_facts_fields(quote):
    data = output(); data['criteria'][0]['citations'][0]['quote'] = quote
    with pytest.raises(ValueError, match='unsupported_quotation'):
        validate_support(MatchingOutput.model_validate(data), tidied_snapshot())


def test_fallback_needs_a_verified_citation_for_the_cited_source():
    s = tidied_snapshot()
    s.evidence[0].citations = [{'source_id': 1}]  # no stored quotation to fall back to
    data = output(); data['criteria'][0]['citations'][0]['quote'] = 'coordinating manager, worker, auditing roles'
    with pytest.raises(ValueError, match='unsupported_quotation'):
        validate_support(MatchingOutput.model_validate(data), s)


def test_prompt_explains_fields_are_tidied_and_fact_citations_are_safe_to_reuse():
    assert 'Fact fields are tidied summaries' in SYSTEM_PROMPT
    assert "Each fact's own citations already hold verified source quotations" in SYSTEM_PROMPT


def test_level_context_always_gives_the_backend_counted_years_and_excludes_projects():
    # Job 847: the quality check added a personal project's months to the internship. The backend count
    # (jobs and internships only) is now in every prompt's level context, single-level vacancies included.
    s = snapshot()
    s.level, s.experience_years, s.relevant_years = None, 0.6, 0.6
    text = matching.level_context(s)
    assert text.startswith("One level only.") and "0.6 years in the role's field" in text and "never projects" in text
    from app.prompts import quality_validation, recommendation
    assert "never add their dates" in quality_validation.SYSTEM_PROMPT
    assert "never add years" in recommendation.SYSTEM_PROMPT and "0.6 years meets a 1 year minimum" in recommendation.SYSTEM_PROMPT and "not with the specialisation years" in recommendation.SYSTEM_PROMPT
