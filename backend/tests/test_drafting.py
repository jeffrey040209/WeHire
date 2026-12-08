import json
from types import SimpleNamespace
import pytest
from pydantic import ValidationError
from app.agents import vacancy_drafting, interview_drafting
from app.agents.model_client import ProviderError
from app.schemas.drafting import DraftSnapshot, VacancyProposal
from app.services.drafting import render_vacancy


def proposal():
    return {'title':'Junior AI Engineer','about_role':'Help deliver internal AI services under guidance.',
        'responsibilities':['Implement and test APIs with review.'],
        'essential_requirements':['Programming fundamentals demonstrated through projects.'],
        'desirable_requirements':['Familiarity with Python.'],'skill_tags':['APIs'],
        'assumptions':['Guided delivery suits junior seniority.'],'citations':[]}


def snapshot(kind='vacancy',**changes):
    return DraftSnapshot(**{'kind':kind,'configuration_id':1,'source_revision':1,
        'brief':{'title':'AI engineer','seniority':'junior'},'short_brief':'Help build a chatbot {untrusted}',
        'facts':{},'model':'synthetic','base_url':'https://dashscope-intl.aliyuncs.com/compatible-mode/v1',
        'repair_attempts':1,'timeout_seconds':30,'max_tokens':8000,'question_count':1,**changes})


class Provider:
    def __init__(self,results):self.results=iter(results);self.messages=[]
    def generate(self,snapshot,messages,context):
        self.messages.append(messages.copy())
        value=next(self.results)
        if isinstance(value,Exception):raise value
        return json.dumps(value) if not isinstance(value,str) else value


def test_vacancy_prompt_separation_schema_and_sections():
    provider=Provider([proposal()]);ctx=SimpleNamespace(check=lambda:None)
    result=vacancy_drafting.draft(ctx,snapshot(),provider=provider)
    assert result['proposal']['title']=='Junior AI Engineer'
    assert '{untrusted}' not in provider.messages[0][0]['content']
    assert '{untrusted}' in provider.messages[0][1]['content'] and 'properties' in provider.messages[0][1]['content']
    text=render_vacancy(VacancyProposal.model_validate(proposal()),snapshot())
    assert 'Requirements\n' in text and 'Company Information' not in text and "What You'll Gain" not in text
    assert 'Salary' not in text


def test_repairs_include_value_free_diagnostics_and_reject_fabricated_quotes():
    wrong=proposal();wrong['citations']=[{'chunk_id':99}]
    provider=Provider([wrong,proposal()])
    result=vacancy_drafting.draft(SimpleNamespace(check=lambda:None),snapshot(),
        passages=[{'chunk_id':7,'text':'Real source text','document_id':1,'version_id':1,'location':'pdf/page/1','page':1}],provider=provider)
    assert result['model_calls']==2 and 'unknown_chunk_id' in provider.messages[1][-1]['content']
    provider=Provider(['bad','bad'])
    with pytest.raises(ProviderError):vacancy_drafting.draft(SimpleNamespace(check=lambda:None),snapshot(),provider=provider)


def test_interview_count_criteria_and_provider_retry_preserved():
    q={'question':'How would you debug an API?','topic':'Debugging','purpose':'Explore investigation.',
        'criterion_ids':[],'expected_indicators':['Reproduce the issue.'],'follow_ups':[]}
    valid={'questions':[q],'assumptions':[]}
    provider=Provider([valid]);result=interview_drafting.draft(SimpleNamespace(check=lambda:None),snapshot('interview'),provider=provider)
    assert len(result['proposal']['questions'])==1
    invalid={'questions':[{**q,'criterion_ids':[99]}],'assumptions':[]}
    with pytest.raises(ProviderError):interview_drafting.draft(SimpleNamespace(check=lambda:None),snapshot('interview'),provider=Provider([invalid,invalid]))
    with pytest.raises(ProviderError) as error:
        interview_drafting.draft(SimpleNamespace(check=lambda:None),snapshot('interview'),provider=Provider([ProviderError('provider_temporary',retry=True)]))
    assert error.value.retry


def test_drafting_records_safe_diagnostics_for_each_rejected_call():
    from app.services.llm_calls import safe_validation_errors
    class Recorder:
        def __init__(self): self.outcomes = []
        def start(self, *args, **kwargs): return len(self.outcomes) + 1
        def response(self, *args): pass
        def finish(self, *args, **kwargs): self.outcomes.append((args, kwargs))
    recorder = Recorder()
    ctx = SimpleNamespace(check=lambda: None, llm_recorder=recorder)
    vacancy_drafting.draft(ctx, snapshot(), provider=Provider([{}, proposal()]))
    first = recorder.outcomes[0][1]['validation_errors']
    assert {'type': 'missing', 'path': ['title']} in first
    assert recorder.outcomes[1][1] == {}
    assert safe_validation_errors(first) == first


def test_diagnostics_strip_values_messages_and_untrusted_paths():
    from app.services.llm_calls import safe_validation_errors
    errors = [{'type': 'missing', 'path': ['questions', 1, 'private@example.com'],
               'input': 'SECRET', 'message': 'PRIVATE'},
              {'type': 'PRIVATE', 'path': [-1, True, 999999999]}] * 30
    result = safe_validation_errors(errors)
    assert len(result) == 20
    assert result[0] == {'type': 'missing', 'path': ['questions', 1, 'unknown_field']}
    assert result[1] == {'type': 'invalid_model_output', 'path': ['unknown_field'] * 3}
    assert 'SECRET' not in json.dumps(result) and 'PRIVATE' not in json.dumps(result)
    assert safe_validation_errors(None) is None


def test_multiple_quotes_from_one_chunk_are_valid_and_exact_duplicates_are_collapsed():
    source = {'chunk_id': 7, 'text': 'Uses Python. Exposes REST APIs.',
              'document_id': 1, 'version_id': 1, 'location': 'pdf/page/1', 'page': 1}
    output = proposal()
    output['citations'] = [
        {'chunk_id': 7, 'quote': 'Uses Python.'},
        {'chunk_id': 7, 'quote': 'Exposes REST APIs.'},
        {'chunk_id': 7, 'quote': 'Uses Python.'},
    ]
    provider = Provider([{**output, 'citations': [{'chunk_id': 7}, {'chunk_id': 7}]}])
    result = vacancy_drafting.draft(SimpleNamespace(check=lambda: None), snapshot(),
        passages=[source], provider=provider)
    assert result['model_calls'] == 1
    assert result['proposal']['citations'] == [{'chunk_id': 7, 'quote': source['text']}]
    from app.agents.drafting_common import validate
    validated = VacancyProposal.model_validate(result['proposal'])
    assert validate(validated, snapshot(), [source]).model_dump() == validated.model_dump()


@pytest.mark.parametrize('citation', [
    {'chunk_id': 8, 'quote': 'Uses Python.'},
    {'chunk_id': 7, 'quote': 'Uses Java.'},
])
def test_citation_normalisation_does_not_hide_invalid_sources_or_quotes(citation):
    from app.agents.drafting_common import validate
    output = proposal()
    output['citations'] = [citation, citation]
    with pytest.raises(ValueError, match='invalid_citation'):
        validate(VacancyProposal.model_validate(output), snapshot(),
                 [{'chunk_id': 7, 'text': 'Uses Python.'}])


def test_citation_diagnostics_identify_each_failure_and_original_array_position():
    from app.agents.drafting_common import validate, feedback, CitationValidationError
    from app.services.llm_calls import safe_validation_errors
    output = proposal()
    output['citations'] = [
        {'chunk_id': 7, 'quote': 'Uses Python.'},
        {'chunk_id': 7, 'quote': 'Uses Python.'},
        {'chunk_id': 99, 'quote': 'PRIVATE QUOTE'},
        {'chunk_id': 7, 'quote': 'PRIVATE FABRICATION'},
    ]
    with pytest.raises(CitationValidationError) as caught:
        validate(VacancyProposal.model_validate(output), snapshot(),
                 [{'chunk_id': 7, 'text': 'Uses Python.'}])
    expected = [
        {'type': 'unknown_chunk_id', 'path': ['citations', 2, 'chunk_id']},
        {'type': 'quote_not_found', 'path': ['citations', 3, 'quote']},
    ]
    assert feedback(caught.value) == expected
    assert safe_validation_errors(feedback(caught.value)) == expected
    assert 'PRIVATE' not in str(caught.value) + json.dumps(feedback(caught.value))


def test_specific_citation_errors_reach_repair_message():
    output = proposal()
    output['citations'] = [{'chunk_id': 99}]
    provider = Provider([output, proposal()])
    result = vacancy_drafting.draft(SimpleNamespace(check=lambda: None), snapshot(), provider=provider)
    assert result['model_calls'] == 2
    repair = provider.messages[1][-1]['content']
    assert 'unknown_chunk_id' in repair and '["citations", 0, "chunk_id"]' in repair


def test_model_contract_uses_ids_only_backend_attaches_original_long_passage():
    from app.schemas.drafting import VacancyModelProposal
    source = {'chunk_id': 7, 'text': 'Original source. ' * 200,
              'document_id': 1, 'version_id': 1, 'location': 'pdf/page/1', 'page': 1}
    output = proposal()
    output['citations'] = [{'chunk_id': 7}]
    provider = Provider([output])
    result = vacancy_drafting.draft(SimpleNamespace(check=lambda: None), snapshot(),
        passages=[source], provider=provider)
    assert result['proposal']['citations'] == [{'chunk_id': 7, 'quote': source['text']}]
    assert 'quote' not in VacancyModelProposal.model_json_schema()['$defs']['SourceSelection']['properties']
    with pytest.raises(ValidationError):
        VacancyModelProposal.model_validate({**output, 'citations': [{'chunk_id': 7, 'quote': 'invented'}]})


def test_unsourced_salary_is_rejected_and_staff_range_is_preserved():
    ctx=SimpleNamespace(check=lambda:None)
    salary={'minimum':4000,'maximum':6000,'currency':'MYR','period':'month'}
    estimate={**proposal(),'salary_range':salary}
    with pytest.raises(ProviderError):
        vacancy_drafting.draft(ctx,snapshot(),provider=Provider([estimate,estimate]))
    # Staff-entered pay is authoritative: a different model range is rejected, not applied.
    fixed=snapshot(brief={'title':'AI engineer','seniority':'junior','salary_min':3000,'salary_max':4500})
    with pytest.raises(ProviderError):
        vacancy_drafting.draft(ctx,fixed,provider=Provider([{**proposal(),'salary_range':salary}]*2))
    kept={**proposal(),'salary_range':{**salary,'minimum':3000,'maximum':4500}}
    assert vacancy_drafting.draft(ctx,fixed,provider=Provider([kept]))['proposal']['salary_range']['minimum']==3000
    # Work mode is never guessed from nothing.
    with pytest.raises(ProviderError):
        vacancy_drafting.draft(ctx,snapshot(),provider=Provider([{**proposal(),'role_details':{'work_mode':'remote'}}]*2))
    with pytest.raises(ValidationError):
        VacancyProposal.model_validate({**proposal(),'salary_range':{**salary,'minimum':9000}})


@pytest.mark.parametrize('field,value', [('seniority','senior'), ('location','Penang'),
    ('employment_type','contract'), ('work_mode','hybrid')])
def test_staff_role_settings_are_input_only_not_model_output(field, value):
    from app.schemas.drafting import VacancyModelProposal
    assert 'role_details' not in VacancyModelProposal.model_json_schema()['properties']
    assert field not in VacancyModelProposal.model_json_schema()['properties']
    with pytest.raises(ValidationError):
        VacancyModelProposal.model_validate({**proposal(), field: value})
    with pytest.raises(ValidationError):
        VacancyModelProposal.model_validate({**proposal(), 'role_details': {field: value}})


def test_staff_role_context_is_sent_but_legacy_model_settings_are_not_in_previous_draft():
    selected = {'title':'Engineer','seniority':'junior','location':'Maluri',
                'employment_type':'full_time','work_mode':'on_site'}
    snap = snapshot(brief=selected, previous_proposal={**proposal(), 'role_details': {'work_mode':'remote'}},
                    instruction='Improve wording', parent_job_id=1)
    provider = Provider([proposal()])
    vacancy_drafting.draft(SimpleNamespace(check=lambda:None), snap, provider=provider)
    content = provider.messages[0][1]['content']
    saved = json.loads(content.split('Saved role details: ',1)[1].split('\nShort staff brief:',1)[0])
    assert all(saved[key] == value for key,value in selected.items())
    previous = json.loads(content.split('Previous proposal (untrusted): ',1)[1].split('\nRequired output schema:',1)[0])
    assert 'role_details' not in previous


def test_project_tech_must_be_named_in_passages_and_both_stacks_render():
    ctx=SimpleNamespace(check=lambda:None)
    source={'chunk_id':7,'text':'The chatbot runs on FastAPI with   PostgreSQL and pgvector.','document_id':1,
            'version_id':1,'location':'pdf/page/1','page':1}
    good={**proposal(),'project_tech_stack':['FastAPI','postgresql and pgvector'],
          'common_tech_stack':['Git','Docker'],'citations':[{'chunk_id':7}]}
    provider=Provider([good])
    result=vacancy_drafting.draft(ctx,snapshot(),passages=[source],provider=provider)
    assert result['proposal']['project_tech_stack']==['FastAPI','postgresql and pgvector']
    prompt=provider.messages[0][0]['content']
    assert 'project_tech_stack' in prompt and 'common_tech_stack' in prompt
    text=render_vacancy(VacancyProposal.model_validate(result['proposal']),snapshot())
    assert 'Tech Stack\nProject stack: FastAPI, postgresql and pgvector\nCommon for this role: Git, Docker' in text
    invented={**good,'project_tech_stack':['Kubernetes']}
    provider=Provider([invented,invented])
    with pytest.raises(ProviderError):
        vacancy_drafting.draft(ctx,snapshot(),passages=[source],provider=provider)
    assert 'unsupported_project_tech' in provider.messages[1][2]['content']
    # Without passages there is no project stack; typical role stack alone is fine.
    with pytest.raises(ProviderError):
        vacancy_drafting.draft(ctx,snapshot(),provider=Provider([{**good,'citations':[]}]*2))
    common_only={**good,'project_tech_stack':[],'citations':[]}
    assert vacancy_drafting.draft(ctx,snapshot(),provider=Provider([common_only]))['proposal']['common_tech_stack']==['Git','Docker']


@pytest.mark.parametrize('brief,lines,ok', [
    ({}, ['Programming fundamentals.'], True),
    ({}, ['At least 2 years of Python experience.'], False),
    ({}, ['Minimum CGPA of 3.00 out of 4.00.'], False),
    ({'min_cgpa':3.0,'min_experience_years':2}, ['Minimum CGPA of 3.00 out of 4.00.','At least 2 years of relevant experience.'], False),
    ({'min_cgpa':3.0}, ['Programming fundamentals.'], True),
    ({'min_cgpa':3.0}, ['Minimum CGPA of 3.50 out of 4.00.'], False),
    ({'min_experience_years':2}, ['At least 2 years of relevant experience.','5+ years with Kubernetes.'], False),
    ({'min_experience_years':0}, ['At least 0 years of relevant experience.'], False),
    ({'min_cgpa':3.0,'min_experience_years':2}, ['Programming fundamentals.'], True),
])
def test_cgpa_and_experience_thresholds_come_only_from_staff(brief, lines, ok):
    snap=snapshot(brief={'title':'AI engineer','seniority':'junior',**brief})
    output={**proposal(),'essential_requirements':lines}
    if ok:
        assert vacancy_drafting.draft(SimpleNamespace(check=lambda:None),snap,provider=Provider([output]))
    else:
        provider=Provider([output,output])
        with pytest.raises(ProviderError):
            vacancy_drafting.draft(SimpleNamespace(check=lambda:None),snap,provider=provider)
        assert 'threshold_mismatch' in provider.messages[1][2]['content']


def test_retired_details_are_absent_from_model_contract_and_historical_reads():
    from app.schemas.drafting import VacancyModelProposal, DraftResult

    assert "missing_details" not in VacancyModelProposal.model_json_schema()["properties"]
    old = {**proposal(), "missing_details": ["Confirm employment details."]}
    assert "missing_details" not in VacancyProposal.model_validate(old).model_dump()
    with pytest.raises(ValidationError):
        VacancyModelProposal.model_validate(old)
    with pytest.raises(ValidationError):
        VacancyProposal.model_validate({**old, "unexpected": True})
    result = vacancy_drafting.draft(SimpleNamespace(check=lambda: None), snapshot(), provider=Provider([proposal()]))
    historical = DraftResult.model_validate({**result, "proposal": old})
    assert "missing_details" not in historical.model_dump()["proposal"]
