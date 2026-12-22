import json
from types import SimpleNamespace
import pytest
from pydantic import ValidationError
from app.agents import vacancy_drafting, interview_drafting
from app.agents.model_client import ProviderError
from app.schemas.drafting import DraftSnapshot, VacancyProposal, VacancyModelProposal, DraftResult, InterviewProposal, per_level_count, interview_levels, MAX_INTERVIEW_QUESTIONS, MAX_INTERVIEW_TOTAL, DraftRequest
from app.services.drafting import render_vacancy
from app.services.llm_calls import safe_validation_errors
from app.agents.drafting_common import validate, feedback, CitationValidationError, question_plan
from app.prompts.vacancy_drafting import SYSTEM_PROMPT
from app.prompts import vacancy_drafting as prompts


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


def test_unknown_source_ids_are_dropped_never_attached():
    wrong=proposal();wrong['citations']=[{'chunk_id':99}]
    provider=Provider([wrong])
    result=vacancy_drafting.draft(SimpleNamespace(check=lambda:None),snapshot(),provider=provider)
    assert result['model_calls']==1 and result['proposal']['citations']==[]


def test_interview_count_criteria_and_provider_retry_preserved():
    q={'question':'How would you debug an API?','topic':'Debugging','purpose':'Explore investigation.',
        'criterion_ids':[],'expected_indicators':['Reproduce the issue.'],'follow_ups':[]}
    valid={'questions':[q],'assumptions':[]}
    provider=Provider([valid]);result=interview_drafting.draft(SimpleNamespace(check=lambda:None),snapshot('interview'),provider=provider)
    assert len(result['proposal']['questions'])==1
    # An unknown criterion id is dropped from the question; a reply with too few questions twice fails.
    invalid={'questions':[{**q,'criterion_ids':[99]}],'assumptions':[]}
    result=interview_drafting.draft(SimpleNamespace(check=lambda:None),snapshot('interview'),provider=Provider([invalid]))
    assert result['proposal']['questions'][0]['criterion_ids']==[]
    with pytest.raises(ProviderError):interview_drafting.draft(SimpleNamespace(check=lambda:None),snapshot('interview'),provider=Provider([{'questions':[],'assumptions':[]}]*2))
    with pytest.raises(ProviderError) as error:
        interview_drafting.draft(SimpleNamespace(check=lambda:None),snapshot('interview'),provider=Provider([ProviderError('provider_temporary',retry=True)]))
    assert error.value.retry


def test_interview_reply_that_is_only_the_question_list_is_accepted_in_one_call():
    # qwen4-max returned the bare question list twice and failed job 837.
    q={'question':'How would you debug an API?','topic':'Debugging','purpose':'Explore investigation.',
        'criterion_ids':[],'expected_indicators':['Reproduce the issue.'],'follow_ups':[]}
    provider=Provider([[q]])
    result=interview_drafting.draft(SimpleNamespace(check=lambda:None),snapshot('interview'),provider=provider)
    assert result['model_calls']==1 and result['proposal']['questions'][0]['question']==q['question']
    assert result['proposal']['assumptions']==[]


def test_drafting_records_safe_diagnostics_for_each_rejected_call():
    class Recorder:
        def __init__(self): self.outcomes = []
        def start(self, *args, **kwargs): return len(self.outcomes) + 1
        def response(self, *args): pass
        def finish(self, *args, **kwargs): self.outcomes.append((args, kwargs))
    recorder = Recorder()
    ctx = SimpleNamespace(check=lambda: None, llm_recorder=recorder)
    with pytest.raises(ProviderError):
        vacancy_drafting.draft(ctx, snapshot(), provider=Provider([{}, {}]))
    assert len(recorder.outcomes) == 2  # the reply and its one retry, each recorded
    first = recorder.outcomes[0][1]['validation_errors']
    assert {'type': 'missing', 'path': ['title']} in first
    assert safe_validation_errors(first) == first


def test_diagnostics_strip_values_messages_and_untrusted_paths():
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
    validated = VacancyProposal.model_validate(result['proposal'])
    assert validate(validated, snapshot(), [source]).model_dump() == validated.model_dump()


@pytest.mark.parametrize('citation', [
    {'chunk_id': 8, 'quote': 'Uses Python.'},
    {'chunk_id': 7, 'quote': 'Uses Java.'},
])
def test_citation_normalisation_does_not_hide_invalid_sources_or_quotes(citation):
    output = proposal()
    output['citations'] = [citation, citation]
    with pytest.raises(ValueError, match='invalid_citation'):
        validate(VacancyProposal.model_validate(output), snapshot(),
                 [{'chunk_id': 7, 'text': 'Uses Python.'}])


def test_citation_diagnostics_identify_each_failure_and_original_array_position():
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


def test_retry_message_names_the_problem_without_values():
    provider=Provider([{'title':'PRIVATE TITLE'},proposal()])
    result=vacancy_drafting.draft(SimpleNamespace(check=lambda:None),snapshot(),provider=provider)
    correction=provider.messages[1][-1]['content']
    assert result['model_calls']==2 and 'missing' in correction and 'PRIVATE TITLE' not in correction


def test_model_contract_uses_ids_only_backend_attaches_original_long_passage():
    source = {'chunk_id': 7, 'text': 'Original source. ' * 200,
              'document_id': 1, 'version_id': 1, 'location': 'pdf/page/1', 'page': 1}
    output = proposal()
    output['citations'] = [{'chunk_id': 7}]
    provider = Provider([output])
    result = vacancy_drafting.draft(SimpleNamespace(check=lambda: None), snapshot(),
        passages=[source], provider=provider)
    assert result['proposal']['citations'] == [{'chunk_id': 7, 'quote': source['text']}]
    assert 'quote' not in VacancyModelProposal.model_json_schema()['$defs']['SourceSelection']['properties']
    # A quote the model writes is never read: only the sent passage is attached.
    assert VacancyModelProposal.model_validate({**output, 'citations': [{'chunk_id': 7, 'quote': 'invented'}]}).citations[0].model_dump() == {'chunk_id': 7}


def test_unsourced_salary_is_dropped_and_staff_range_is_preserved():
    ctx=SimpleNamespace(check=lambda:None)
    salary={'minimum':4000,'maximum':6000,'currency':'MYR','period':'month'}
    estimate={**proposal(),'salary_range':salary}
    assert vacancy_drafting.draft(ctx,snapshot(),provider=Provider([estimate]))['proposal']['salary_range'] is None
    # Staff-entered pay is authoritative: a different model range is dropped, never applied.
    fixed=snapshot(brief={'title':'AI engineer','seniority':'junior','salary_min':3000,'salary_max':4500})
    assert vacancy_drafting.draft(ctx,fixed,provider=Provider([{**proposal(),'salary_range':salary}]))['proposal']['salary_range'] is None
    kept={**proposal(),'salary_range':{**salary,'minimum':3000,'maximum':4500}}
    assert vacancy_drafting.draft(ctx,fixed,provider=Provider([kept]))['proposal']['salary_range']['minimum']==3000
    # Work mode is never guessed from nothing: a model value is ignored.
    guessed=vacancy_drafting.draft(ctx,snapshot(),provider=Provider([{**proposal(),'role_details':{'work_mode':'remote'}}]))
    assert guessed['proposal']['role_details']['work_mode']==''
    with pytest.raises(ValidationError):
        VacancyProposal.model_validate({**proposal(),'salary_range':{**salary,'minimum':9000}})


@pytest.mark.parametrize('field,value', [('seniority','senior'), ('location','Penang'),
    ('employment_type','contract'), ('work_mode','hybrid')])
def test_staff_role_settings_are_input_only_not_model_output(field, value):
    assert 'role_details' not in VacancyModelProposal.model_json_schema()['properties']
    assert field not in VacancyModelProposal.model_json_schema()['properties']
    # Model values for staff settings are ignored, never read into the proposal.
    for reply in ({**proposal(), field: value}, {**proposal(), 'role_details': {field: value}}):
        parsed = VacancyModelProposal.model_validate(reply).model_dump()
        assert field not in parsed and 'role_details' not in parsed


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
    # A project technology no passage names moves to the role's common stack instead of failing the draft.
    invented={**good,'project_tech_stack':['FastAPI','Kubernetes']}
    moved=vacancy_drafting.draft(ctx,snapshot(),passages=[source],provider=Provider([invented]))['proposal']
    assert moved['project_tech_stack']==['FastAPI'] and moved['common_tech_stack']==['Git','Docker','Kubernetes']
    # Without passages there is no project stack; its items become common stack.
    unsourced=vacancy_drafting.draft(ctx,snapshot(),provider=Provider([{**good,'citations':[]}]))['proposal']
    assert unsourced['project_tech_stack']==[] and 'FastAPI' in unsourced['common_tech_stack']
    common_only={**good,'project_tech_stack':[],'citations':[]}
    assert vacancy_drafting.draft(ctx,snapshot(),provider=Provider([common_only]))['proposal']['common_tech_stack']==['Git','Docker']


@pytest.mark.parametrize('brief,lines,ok', [
    ({}, ['Programming fundamentals.'], True),
    ({}, ['Minimum CGPA of 3.00 out of 4.00.'], False),
    ({'min_cgpa':3.0,'min_experience_years':2}, ['Minimum CGPA of 3.00 out of 4.00.','At least 2 years of relevant experience.'], False),
    ({'min_cgpa':3.0}, ['Programming fundamentals.'], True),
    ({'min_cgpa':3.0}, ['Minimum CGPA of 3.50 out of 4.00.'], False),
    ({'min_cgpa':3.0,'min_experience_years':2}, ['Programming fundamentals.'], True),
    ({'min_experience_years':3}, ['3+ years of professional backend experience.'], True),
])
def test_cgpa_comes_only_from_staff_while_experience_years_may_be_stated(brief, lines, ok):
    snap=snapshot(brief={'title':'AI engineer','seniority':'junior',**brief})
    output={**proposal(),'essential_requirements':lines}
    # A CGPA line is removed (CGPA comes only from the staff form); other lines stay as written. When it was the
    # only requirement there is nothing left to show, so the one retry asks again.
    kept=[line for line in lines if 'CGPA' not in line]
    result=vacancy_drafting.draft(SimpleNamespace(check=lambda:None),snap,provider=Provider([output,proposal()]))
    assert result['model_calls']==(1 if kept else 2)
    assert result['proposal']['essential_requirements']==(kept if kept else proposal()['essential_requirements'])


def test_retired_details_are_absent_from_model_contract_and_historical_reads():

    assert "missing_details" not in VacancyModelProposal.model_json_schema()["properties"]
    old = {**proposal(), "missing_details": ["Confirm employment details."]}
    assert "missing_details" not in VacancyProposal.model_validate(old).model_dump()
    assert "missing_details" not in VacancyModelProposal.model_validate(old).model_dump()  # ignored in a reply
    with pytest.raises(ValidationError):
        VacancyProposal.model_validate({**old, "unexpected": True})  # stored proposals stay strict
    result = vacancy_drafting.draft(SimpleNamespace(check=lambda: None), snapshot(), provider=Provider([proposal()]))
    historical = DraftResult.model_validate({**result, "proposal": old})
    assert "missing_details" not in historical.model_dump()["proposal"]


def test_prompt_states_staff_experience_years_in_about_role_and_requirements():
    assert "when staff have stated how many years the role needs, state that exact figure" in SYSTEM_PROMPT
    assert "In about_role, mention it once" in SYSTEM_PROMPT
    assert "In essential_requirements, include one requirement stating it" in SYSTEM_PROMPT


def test_fresh_draft_follows_short_brief_not_the_saved_description():
    assert 'the short staff brief says what this person will actually do' in prompts.SYSTEM_PROMPT
    assert 'follow the brief, not the usual meaning of the title' in prompts.SYSTEM_PROMPT
    assert 'usually 8 to 12' in prompts.SYSTEM_PROMPT
    assert 'do not ask a senior to lead, manage or mentor others unless the short brief says so' in prompts.SYSTEM_PROMPT
    ctx=SimpleNamespace(check=lambda:None)
    saved={'title':'AI engineer','seniority':'junior','jd':'Train machine learning models OLDTEXT','responsibilities':'Monitor drift OLDDUTY'}
    # A fresh draft hides the earlier description, so the model writes from the new short brief.
    provider=Provider([proposal()]);vacancy_drafting.draft(ctx,snapshot(brief=saved),provider=provider)
    assert 'OLDTEXT' not in provider.messages[0][1]['content'] and 'OLDDUTY' not in provider.messages[0][1]['content']
    # Without a short brief the saved description is the only guide, so it stays.
    provider=Provider([proposal()]);vacancy_drafting.draft(ctx,snapshot(brief=saved,short_brief=''),provider=provider)
    assert 'OLDTEXT' in provider.messages[0][1]['content']


def leveled_snapshot(count=2):
    anchors=[{'rating':r,'description':f'Rating {r}.'} for r in range(1,5)]
    criteria=[{'criterion_id':i,'name':name,'description':'Builds APIs.','weight':'50','anchors':anchors,'level':level}
        for i,name,level in [(11,'API delivery','junior'),(12,'Testing','junior'),(21,'API design','senior'),(22,'Mentoring','senior')]]
    return snapshot('interview',question_count=count,criteria=criteria,
        brief={'title':'Backend engineer','seniority':'junior','levels':[{'level':'junior','min_years':0,'max_years':3},{'level':'senior','min_years':3}]})


def leveled_question(n,level,ids):
    return {'question':f'Question {level} {n}?','topic':'APIs','purpose':'Explore delivery.','criterion_ids':ids,'level':level,
        'expected_indicators':['Explains the approach.'],'follow_ups':[]}


def test_multi_level_roles_get_questions_for_each_level_citing_only_that_level():
    # Senior first from the model; stored junior first, two each.
    questions=[leveled_question(1,'senior',[21]),leveled_question(2,'senior',[22]),leveled_question(1,'junior',[11]),leveled_question(2,'junior',[11,12])]
    provider=Provider([{'questions':questions,'assumptions':[]}])
    result=interview_drafting.draft(SimpleNamespace(check=lambda:None),leveled_snapshot(),provider=provider)
    assert [q['level'] for q in result['proposal']['questions']]==['junior','junior','senior','senior']
    prompt=provider.messages[0][1]['content']
    assert '2 questions for each level: junior, senior (4 in total)' in prompt


@pytest.mark.parametrize('questions,error',[
    # A level is missing its share of questions.
    ([leveled_question(1,'junior',[11]),leveled_question(2,'junior',[12]),leveled_question(3,'junior',[11]),leveled_question(1,'senior',[21])],'question_count_mismatch'),
    # A senior question cites a junior criterion.
    ([leveled_question(1,'junior',[11]),leveled_question(2,'junior',[12]),leveled_question(1,'senior',[11]),leveled_question(2,'senior',[22])],'invalid_criterion_id'),
    # A question has no level, or one the vacancy does not have.
    ([leveled_question(1,'junior',[11]),leveled_question(2,'junior',[12]),leveled_question(1,'',[]),leveled_question(2,'senior',[22])],'invalid_level'),
    ([leveled_question(1,'junior',[11]),leveled_question(2,'junior',[12]),leveled_question(1,'lead',[]),leveled_question(2,'senior',[22])],'invalid_level'),
])
def test_multi_level_questions_are_rejected_when_a_level_is_wrong(questions,error):
    with pytest.raises(ValueError) as caught:
        validate(InterviewProposal.model_validate({'questions':questions,'assumptions':[]}),leveled_snapshot(),[])
    assert str(caught.value)==error and feedback(caught.value)==[{'type':error}]


def test_single_level_roles_keep_one_set_without_levels():
    q={**leveled_question(1,'junior',[]),'question':'How would you debug an API?'}
    checked=validate(InterviewProposal.model_validate({'questions':[q],'assumptions':[]}),snapshot('interview'),[])
    assert checked.questions[0].level==''
    assert 'single-level role' in question_plan(snapshot('interview'))


def test_per_level_count_keeps_every_level_within_one_call():
    assert interview_levels(['senior','junior','senior',''])==['junior','senior']
    assert interview_levels(['junior','junior'])==[] and interview_levels(['',''])==[]
    assert MAX_INTERVIEW_QUESTIONS==8
    assert per_level_count(3,['junior','senior'])==3 and per_level_count(8,['junior','senior'])==8
    assert per_level_count(8,['intern','junior','senior'])==8
    five=['intern','junior','senior','lead','manager']
    assert per_level_count(8,five)==MAX_INTERVIEW_TOTAL//5
    assert per_level_count(7,[])==7 and per_level_count(15,[])==8


def test_question_count_is_capped_at_eight_per_level():
    assert DraftRequest(revision=1,question_count=8).question_count==8
    with pytest.raises(ValidationError):
        DraftRequest(revision=1,question_count=9)
