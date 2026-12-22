"""Bounded LLM question proposals; no publication authority or candidate data."""

import json
import logging
from pydantic import ValidationError
from app.schemas.model_output import list_reply
from app.agents.model_client import AlibabaProvider, retry_once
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
    def parse(raw):
        proposal = QuestionnaireDraft.model_validate_json(list_reply(raw, "questions", "question", review_flags=[]))
        validate_coverage(proposal, snapshot.rules)
        return proposal

    def log(number, issues):
        logger.warning("Questionnaire validation rejected: configuration_id=%s call=%s issues=%s",
            snapshot.configuration_id, number, json.dumps(issues))

    proposal, calls = retry_once(context, snapshot, messages, parse, provider=provider, agent_name="clarification",
        purpose="revision" if snapshot.parent_questionnaire_id else "generation", feedback=safe_feedback, log=log)
    return QuestionnaireResult(
        configuration_id=snapshot.configuration_id,
        source_revision=snapshot.source_revision,
        draft=proposal,
        provider=snapshot.provider,
        model=snapshot.model,
        model_calls=calls,
    ).model_dump(mode="json")
