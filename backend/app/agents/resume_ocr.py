"""Same-provider vision OCR, with explicit provenance and per-request accounting."""

from pydantic import Field, model_validator
from app.schemas.evidence import Contract
from app.agents.model_client import AlibabaProvider, CallContext, ProviderError
from app.prompts.resume_ocr import PROMPT, system_prompt, synthetic_example
from app.prompts.rendering import render_prompt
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
    provider = provider or AlibabaProvider()
    messages = [
        {"role": "system", "content": system_prompt()},
        {
            "role": "user",
            "content": [
                {
                    "type": "text",
                    "text": render_prompt(
                        PROMPT,
                        page=page,
                        output_schema=Transcription.model_json_schema(),
                        synthetic_example=synthetic_example(),
                    ),
                },
                {"type": "image_url", "image_url": {"url": image}},
            ],
        },
    ]
    recorder = getattr(context, "llm_recorder", None)

    context.check()
    number = first_call
    identifier = (
        recorder.start(
            snapshot, number, None, agent_name="resume_ocr", purpose="transcription"
        )
        if recorder
        else None
    )
    observed = CallContext(context, recorder, identifier)

    try:
        raw = provider.generate(snapshot, messages, observed)
        observed.record_response({})
        context.check()
        result = Transcription.model_validate_json(raw)
        observed.finish("completed", "passed")
        return (result, 1)
    except (ValueError, ProviderError) as error:
        invalid = (
            not isinstance(error, ProviderError) or error.code == "invalid_model_output"
        )
        observed.finish(
            "completed" if invalid else "failed",
            "failed" if invalid else "not_run",
            "invalid_model_output" if invalid else error.code,
        )
        if not invalid:
            raise
        raise ProviderError("invalid_model_output") from None
    except BaseException:
        observed.finish("interrupted", "not_run", "call_interrupted")
        raise
