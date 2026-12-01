"""Same-provider vision OCR, with explicit provenance and bounded repair/call accounting."""
import json
from types import SimpleNamespace
from pydantic import Field, model_validator
from app.schemas.evidence import Contract
from app.agents.model_client import AlibabaProvider, CallContext, ProviderError
from app.prompts.resume_ocr import system_prompt, repair_prompt, synthetic_example, PROMPT_VERSION, SCHEMA_VERSION
from app.services.document_processing import ProcessingError

class Transcription(Contract):
    text: str | None = Field(default=None, max_length=20000)
    readable: bool
    @model_validator(mode="after")
    def coherent(self):
        if self.readable and not (self.text and self.text.strip()):
            raise ValueError("Empty transcription")
        if not self.readable and self.text is not None:
            raise ValueError("Unreadable text must be null")
        return self

def transcribe(context, snapshot, image, page, first_call, *, provider=None):
    if not snapshot.vision_enabled:
        raise ProcessingError("ocr_unavailable")
    provider=provider or AlibabaProvider()
    # The OCR prompt/schema have their own provenance, separate from extraction.
    # OCR always uses the active prompt/schema; queued labels never select instructions.
    prompt_version = PROMPT_VERSION
    call_snapshot=SimpleNamespace(**{**snapshot.model_dump(),"prompt_version":prompt_version,"schema_version":SCHEMA_VERSION})
    messages=[{"role":"system","content":system_prompt()},{"role":"user","content":[
        {"type":"text","text":json.dumps({"page":page,"schema":Transcription.model_json_schema(), "synthetic_example":synthetic_example()})},
        {"type":"image_url","image_url":{"url":image}}]}]
    recorder=getattr(context,"llm_recorder",None)
    parent=None
    for repair in range(snapshot.repair_attempts+1):
        context.check()
        number=first_call+repair
        identifier=recorder.start(call_snapshot,number,parent,agent_name="resume_ocr",purpose="repair" if repair else "transcription") if recorder else None
        observed=CallContext(context,recorder,identifier)
        parent=identifier
        try:
            raw=provider.generate(call_snapshot,messages,observed)
            observed.record_response({})
            context.check()
            result=Transcription.model_validate_json(raw)
            observed.finish("completed","passed")
            return result,repair+1
        except (ValueError,ProviderError) as error:
            invalid=not isinstance(error,ProviderError) or error.code=="invalid_model_output"
            observed.finish("completed" if invalid else "failed","failed" if invalid else "not_run",
                "invalid_model_output" if invalid else error.code)
            if not invalid:raise
            if repair==snapshot.repair_attempts:raise ProviderError("invalid_model_output") from None
            messages=messages[:2]+[{"role":"user","content":repair_prompt()}]
        except BaseException:
            observed.finish("interrupted","not_run","call_interrupted")
            raise
