"""Bounded LLM question proposals; no publication authority or candidate data."""

import json
import logging
from pydantic import ValidationError
from app.agents.model_client import AlibabaProvider, CallContext, ProviderError
from app.prompts.clarification import SYSTEM_PROMPT, PROMPT, synthetic_example
from app.prompts.rendering import render_prompt
from app.schemas.questionnaire import (
    QuestionnaireDraft,
    QuestionnaireResult,
    validate_coverage,
)

logger = logging.getLogger(__name__)
SAFE_PATHS = {
    "questions",
    "review_flags",
    "rule_id",
    "question",
    "reason",
    "combination",
}


def safe_feedback(error):
    if isinstance(error, ValidationError):
        return [
            {
                "type": item["type"],
                "path": [
                    (
                        part
                        if isinstance(part, int) or part in SAFE_PATHS
                        else "unknown_field"
                    )
                    for part in item["loc"]
                ],
            }
            for item in error.errors(
                include_input=False, include_context=False, include_url=False
            )[:20]
        ]
    code = str(error)
    return [
        {
            "type": (
                code
                if code
                in {
                    "unknown_rule_id",
                    "missing_rule_id",
                    "duplicate_review_flag",
                    "rule_question_flag_conflict",
                    "rule_question_limit",
                    "mixed_combination",
                    "duplicate_question",
                }
                else "invalid_model_output"
            )
        }
    ]


def draft(context, snapshot, *, provider=None):
    provider = provider or AlibabaProvider()
    content = render_prompt(
        PROMPT,
        configuration_id=snapshot.configuration_id,
        mandatory_rules=[rule.model_dump() for rule in snapshot.rules],
        role_context=snapshot.role_context.model_dump(),
        revision_request=snapshot.instruction,
        previous_draft=(
            snapshot.previous_draft.model_dump() if snapshot.previous_draft else None
        ),
        output_schema=QuestionnaireDraft.model_json_schema(),
        synthetic_example=synthetic_example(),
    )
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": content},
    ]
    recorder = getattr(context, "llm_recorder", None)
    context.check()
    identifier = (
        recorder.start(
            snapshot,
            1,
            None,
            agent_name="clarification",
            purpose="revision" if snapshot.parent_questionnaire_id else "generation",
        )
        if recorder
        else None
    )

    observed = CallContext(context, recorder, identifier)
    raw = None
    try:
        raw = provider.generate(snapshot, messages, observed)
        observed.record_response({})
        context.check()
        proposal = QuestionnaireDraft.model_validate_json(raw)
        validate_coverage(proposal, snapshot.rules)
        observed.finish("completed", "passed")
        return QuestionnaireResult(
            configuration_id=snapshot.configuration_id,
            source_revision=snapshot.source_revision,
            draft=proposal,
            provider=snapshot.provider,
            model=snapshot.model,
            model_calls=1,
        ).model_dump(mode="json")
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
        feedback = safe_feedback(error)
        logger.warning(
            "Questionnaire validation rejected: configuration_id=%s call=%s issues=%s",
            snapshot.configuration_id,
            1,
            json.dumps(feedback),
        )
        raise ProviderError("invalid_model_output") from None
    except BaseException:
        observed.finish("interrupted", "not_run", "call_interrupted")
        raise
