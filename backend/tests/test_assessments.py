"""Assessment image and report contracts; no live providers."""
import io
from types import SimpleNamespace
import pytest
from PIL import Image
from pydantic import ValidationError
from app.services.assessment_images import validate,preview,ImageError,MAX_BYTES
from app.schemas.assessment import AssessmentSnapshot, Explanation, ReportExtraction
from app.agents.assessment_common import interpret, validate_report, feedback
from app.agents.model_client import ProviderError
import json
from app.crud import documents as document_store
from app.core.security import role_names
from app.services import application_context, assessments, documents


def picture(fmt='PNG'):
    result=io.BytesIO();Image.new('RGB',(40,30),'white').save(result,format=fmt);return result.getvalue()

def snapshot(kind='disc'):
    return AssessmentSnapshot(submission_id=1,application_id=2,configuration_id=3,source_revision=1,kind=kind,image_ids=[1],
        model='synthetic',base_url='https://dashscope-intl.aliyuncs.com/compatible-mode/v1',timeout_seconds=30,max_tokens=2000,repair_attempts=1)

def extracted():
    return {'status':'readable','transcriptions':[{'image':1,'text':'Reported style: D.'}],
        'fields':[{'label':'Reported style','value':'D','image':1,'quote':'Reported style: D.'}]}

def explanation():
    return {'summary_sentences':['The uploaded report labels its style as D.','This candidate-uploaded result is unverified.'],
        'highlights':['D','unverified'],'limitations':['A screenshot is not an independently verified assessment.']}

def test_image_validation_original_preserved_and_preview_reencoded():
    original=picture();metadata,data=validate(original,'result.png')
    assert data==original and metadata['width']==40 and metadata['media_type']=='image/png'
    assert preview(original).startswith('data:image/jpeg;base64,')

@pytest.mark.parametrize('data,name',[(b'<svg/>','result.png'),(b'broken','bad.jpg'),(picture(),'result.jpg'),(picture(),'result.svg'),(b'x'*(MAX_BYTES+1),'x.png')])
def test_bad_images_rejected(data,name):
    with pytest.raises(ImageError):validate(data,name)


def test_animated_images_rejected():
    raw=io.BytesIO();frames=[Image.new('RGB',(4,4),color) for color in ['red','blue']]
    frames[0].save(raw,format='PNG',save_all=True,append_images=frames[1:])
    with pytest.raises(ImageError):validate(raw.getvalue(),'animation.png')

@pytest.mark.parametrize('kind',['disc','iq'])
def test_two_phase_report_only_agent(kind):
    seen=[];responses=iter([extracted(),explanation()])
    class Provider:
        def generate(self,snap,messages,context):
            seen.append(messages);return json.dumps(next(responses))
    result=interpret(SimpleNamespace(check=lambda:None),snapshot(kind),['data:image/png;base64,synthetic'],'mensa' if kind=='iq' else '123test',provider=Provider())
    assert len(seen)==2 and result['kind']==kind
    assert len(result['explanation']['summary_sentences'])==2
    assert 'image_url' in str(seen[0]) and 'image_url' not in str(seen[1])
    assert 'role_context' not in str(seen) and 'screening_result' not in str(seen)


def test_summary_wording_is_normalised_instead_of_failing():
    value=Explanation.model_validate({'summary_sentences':['The **report** labels its style as <b>D</b>, e.g. direct','It is unverified. Screenshots may be cropped.'],
        'highlights':['style as D','UNVERIFIED','invented phrase','D'],'limitations':[],'notes':'extra key'})
    assert value.summary_sentences==['The report labels its style as D, e.g. direct.','It is unverified. Screenshots may be cropped.']
    assert value.highlights==['style as D','unverified','D'] and value.limitations


def test_empty_summary_still_fails():
    for values in [{**explanation(),'summary_sentences':[]},{**explanation(),'summary_sentences':['<b></b>','  ']}]:
        with pytest.raises(ValidationError):Explanation.model_validate(values)


def test_unsupported_report_fields_are_dropped_not_fatal():
    for field in [dict(extracted()['fields'][0],image=2),dict(extracted()['fields'][0],quote='Invented quotation'),dict(extracted()['fields'][0],value='Made up score')]:
        report=validate_report(ReportExtraction.model_validate({**extracted(),'fields':[field]}),1)
        assert report.fields==[] and report.status=='partial'


def test_report_matching_ignores_case_quotes_and_whitespace():
    raw={'status':'Readable','transcriptions':[{'image':1,'text':'Your  DISC style:\nDominance – “High”'},{'image':1,'text':'Page 2'}],
        'fields':[{'label':'Style','value':'dominance - "high"','image':1,'quote':'DISC style: Dominance – “High”','confidence':0.9}],'extra':True}
    report=validate_report(ReportExtraction.model_validate(raw),2)
    assert report.status=='readable' and len(report.fields)==1
    assert [t.image for t in report.transcriptions]==[1,2] and 'Page 2' in report.transcriptions[0].text


def test_no_usable_transcription_fails_with_named_diagnostic():
    with pytest.raises(ValueError) as error:
        validate_report(ReportExtraction.model_validate({**extracted(),'transcriptions':[{'image':3,'text':'x'}]}),1)
    assert feedback(error.value)==[{'type':'invalid_image_reference'}]
    with pytest.raises(ValidationError) as error:Explanation.model_validate({'summary_sentences':[]})
    assert feedback(error.value)[0]['path']==['summary_sentences']


def test_repair_prompt_names_failing_path_and_call_records_it():
    seen=[];finished=[];responses=iter([extracted(),{'summary_sentences':[]},explanation()])
    class Recorder:
        def start(self,*args,**kwargs):return len(finished)+1
        def response(self,*args):pass
        def finish(self,identifier,status,validation,error,duration,**kwargs):finished.append((validation,kwargs.get('validation_errors')))
    class Provider:
        def generate(self,snap,messages,context):
            seen.append(messages);return json.dumps(next(responses))
    # The explanation's empty summary is recorded with its path, then its one retry answers.
    result=interpret(SimpleNamespace(check=lambda:None,llm_recorder=Recorder()),snapshot(),['data:image/png;base64,x'],'123test',provider=Provider())
    assert len(seen)==3 and result['explanation']
    assert finished[1]==('failed',[{'type':'too_short','path':['summary_sentences']}]) and finished[2][0]=='passed'
    assert 'summary_sentences' in seen[2][-1]['content']


def legacy(db,app_id,user_id,kind='iq',provider='mensa',count=1,key=None,interpret=True):
    """Seed a pre-retirement screenshot submission the way the old upload stored it; returns the submission."""
    application=document_store.application(db,app_id)
    config=documents.context(db,application)[1]
    application_context.pin(db,application,config,user_id,'candidate_confirmation')
    submission=assessments.store.add_submission(db,application_id=app_id,configuration_id=config.id,kind=kind,provider=provider,
        uploaded_by=user_id,idempotency_key=key or f'legacy-{kind}-{app_id}')
    for position in range(1,count+1):
        assessments.store.add_image(db,submission.id,position,validate(picture(),f'{kind}-{position}.png'))
    actor=next((u for u in assessments.store.assigned_users(db,application.vacancy_id)
        if role_names(db,u.id).intersection({'hr','hiring_manager'})),None)
    if interpret and actor:assessments.enqueue(db,application,submission,actor.id,'upload')
    db.commit()
    return submission
