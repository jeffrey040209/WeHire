"""Bounded vision transcription followed by report-only explanation; no screening context."""
import json
import unicodedata
from pydantic import ValidationError
from app.agents.model_client import AlibabaProvider, CallContext, ProviderError
from app.prompts import assessment as prompts
from app.prompts.rendering import render_prompt
from app.schemas.assessment import ReportExtraction, Explanation, AssessmentResult, ImageText


def flat(text):
    """Comparison form: case, quotes, dashes and whitespace differences are not evidence of fabrication."""
    text=unicodedata.normalize("NFKC",str(text)).casefold()
    text=text.translate(str.maketrans({"‘":"'","’":"'","“":'"',"”":'"',"–":"-","—":"-","−":"-","\u00a0":" "}))
    return " ".join(text.split())


def validate_report(report, count):
    """Keep only fields traceable to their image transcription; fail only on unusable output."""
    texts={}
    for item in report.transcriptions:
        if item.image<=count:texts[item.image]=(texts.get(item.image,"")+"\n"+item.text).strip()
    if not texts:raise ValueError("invalid_image_reference")
    transcriptions=[ImageText(image=number,text=texts.get(number,"")[:12000]) for number in range(1,count+1)]
    keep=lambda fact:fact.image in texts and flat(fact.quote) in flat(texts[fact.image]) and flat(fact.value) in flat(fact.quote)
    fields=[] if report.status in {"unreadable","wrong_type"} else [fact for fact in report.fields if keep(fact)]
    status="partial" if report.status=="readable" and not fields else report.status
    return report.model_copy(update={"transcriptions":transcriptions,"fields":fields,"status":status})


FIELDS={"status","transcriptions","fields","image","text","label","value","quote","summary_sentences","highlights","limitations"}


def feedback(error):
    """Value-free paths/types so the repair prompt and llm_calls show exactly what failed."""
    if isinstance(error,ValidationError):
        return [{"type":e["type"],"path":[p if isinstance(p,int) or p in FIELDS else "unknown_field" for p in e["loc"]]}
            for e in error.errors(include_input=False,include_context=False,include_url=False)[:20]]
    return [{"type":str(error) if str(error)=="invalid_image_reference" else "invalid_model_output"}]


def request(context, snapshot, provider, messages, schema, agent_name, start, validate=lambda value:value):
    recorder=getattr(context,'llm_recorder',None);parent=None;original=list(messages)
    for repair in range(snapshot.repair_attempts+1):
        context.check()
        identifier=recorder.start(snapshot,start+repair,parent,agent_name=agent_name,purpose='repair' if repair else 'transcription' if agent_name=='assessment_ocr' else 'generation') if recorder else None
        parent=identifier;observed=CallContext(context,recorder,identifier);raw=''
        try:
            raw=provider.generate(snapshot,messages,observed);observed.record_response({});context.check()
            value=validate(schema.model_validate_json(raw));observed.finish('completed','passed')
            return value,repair+1
        except (ValueError,ProviderError) as error:
            invalid=not isinstance(error,ProviderError) or error.code=='invalid_model_output'
            details=feedback(error) if invalid else None
            observed.finish('completed' if invalid else 'failed','failed' if invalid else 'not_run','invalid_model_output' if invalid else error.code,validation_errors=details)
            if not invalid:raise
            if repair==snapshot.repair_attempts:raise ProviderError('invalid_model_output') from None
            messages=original+[{'role':'user','content':render_prompt(prompts.REPAIR,previous=raw[:30000],errors=json.dumps(details)+' Fix only the listed paths; keep the schema shape and the original evidence.')}]
        except BaseException:
            observed.finish('interrupted','not_run','call_interrupted');raise


def interpret(context,snapshot,images,reported_provider,*,provider=None):
    provider=provider or AlibabaProvider()
    content=[{'type':'text','text':render_prompt(prompts.OCR_PROMPT,kind=snapshot.kind,schema=ReportExtraction.model_json_schema())}]
    content.extend({'type':'image_url','image_url':{'url':image}} for image in images)
    extracted,used=request(context,snapshot,provider,[{'role':'system','content':prompts.OCR_SYSTEM},{'role':'user','content':content}],
        ReportExtraction,'assessment_ocr',1,lambda value:validate_report(value,len(images)))
    explanation,_=request(context,snapshot,provider,[{'role':'system','content':prompts.EXPLAIN_SYSTEM},
        {'role':'user','content':render_prompt(prompts.EXPLAIN_PROMPT,kind=snapshot.kind,provider=reported_provider,
            report=extracted.model_dump(),schema=Explanation.model_json_schema())}],Explanation,
        'disc_interpretation' if snapshot.kind=='disc' else 'iq_interpretation',used+1)
    return AssessmentResult(submission_id=snapshot.submission_id,kind=snapshot.kind,extracted=extracted,explanation=explanation).model_dump(mode='json')
