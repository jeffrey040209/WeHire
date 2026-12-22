"""Same-provider vision OCR, with explicit provenance and per-request accounting."""

from app.schemas.ocr import Transcription
from app.agents.model_client import AlibabaProvider, retry_once
from app.prompts.resume_ocr import PROMPT, system_prompt
from app.prompts.rendering import render_prompt
from app.services.document_processing import ProcessingError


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
                    ),
                },
                {"type": "image_url", "image_url": {"url": image}},
            ],
        },
    ]
    def feedback(error):
        return [{"type": e["type"], "path": [p for p in e["loc"] if isinstance(p, int) or p in ("readable", "text")]}
            for e in error.errors(include_input=False, include_context=False, include_url=False)[:10]] \
            if hasattr(error, "errors") else [{"type": "invalid_model_output"}]

    return retry_once(context, snapshot, messages, Transcription.model_validate_json, provider=provider,
        agent_name="resume_ocr", purpose="transcription", feedback=feedback, log=lambda number, issues: None,
        first_call=first_call)
