"""Bounded native tool loop; no database queries or recruitment mutations."""

import json
from pydantic import ValidationError
from langsmith import tracing_context
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import StructuredTool
from app.agents.model_client import AlibabaProvider, CallContext, ProviderError
from app.prompts.staff_assistant import SYSTEM_PROMPT, REPAIR_PROMPT
from app.prompts.rendering import render_prompt
from app.schemas.assistant import AssistantAnswer, AssistantResult
from app.tools.staff_reads import build, CONTRACTS

MAX_ROUNDS = 5
MAX_TOOLS = 8


SAFE_FIELDS = frozenset(
    {
        "kind",
        "answer",
        "reference_ids",
        "limit",
        "offset",
        "vacancy_id",
        "application_id",
        "recommendation",
        "decision",
        "start_date",
        "end_date",
    }
)


class AnswerValidationError(ValueError):
    def __init__(self, code, path):
        self.code, self.path = code, path
        super().__init__(code)


def validation_feedback(error):
    """Value-free, bounded diagnostics. Never include response values or error messages."""
    if isinstance(error, ValidationError):
        return [
            {
                "type": item["type"],
                "path": [
                    (
                        part
                        if (type(part) is int and 0 <= part <= 10000)
                        or (isinstance(part, str) and part in SAFE_FIELDS)
                        else "unknown_field"
                    )
                    for part in item["loc"][:12]
                ],
            }
            for item in error.errors(
                include_input=False, include_context=False, include_url=False
            )[:20]
        ]
    if isinstance(error, AnswerValidationError):
        return [{"type": error.code, "path": error.path}]
    return [{"type": "invalid_model_output"}]


def validate_answer(content, allowed_refs):
    answer = AssistantAnswer.model_validate_json(content)
    seen = set()
    for index, identifier in enumerate(answer.reference_ids):
        if identifier in seen:
            raise AnswerValidationError(
                "assistant_duplicate_reference", ["reference_ids", index]
            )
        if identifier not in allowed_refs:
            raise AnswerValidationError(
                "assistant_unknown_reference", ["reference_ids", index]
            )
        seen.add(identifier)
    if answer.kind == "factual" and not answer.reference_ids:
        raise AnswerValidationError("assistant_references_required", ["reference_ids"])
    if answer.kind != "factual" and answer.reference_ids:
        raise AnswerValidationError(
            "assistant_references_not_allowed", ["reference_ids"]
        )
    if (
        "http://" in answer.answer
        or "https://" in answer.answer
        or "](" in answer.answer
    ):
        raise AnswerValidationError("assistant_links_not_allowed", ["answer"])
    return answer


FINAL_TOOL = "submit_staff_answer"


def answer_tool():
    def output(**values):
        # This tool is an output contract, never a recruitment action or database tool.
        raise RuntimeError("The assistant validates final arguments directly")

    return StructuredTool.from_function(
        name=FINAL_TOOL,
        description="Finish the conversation turn with a structured answer, clarification or unsupported-request explanation. Call this alone after any necessary read tools.",
        args_schema=AssistantAnswer,
        func=output,
    )


def run(context, snapshot, history, execute, *, provider=None):
    provider = provider or AlibabaProvider()
    messages = [
        {
            "role": "system",
            "content": render_prompt(
                SYSTEM_PROMPT,
                output_schema=AssistantAnswer.model_json_schema(),
                max_rounds=MAX_ROUNDS,
                max_tools=MAX_TOOLS,
            ),
        },
        *history,
    ]
    read_tools = build(execute)
    final_tool = answer_tool()
    allowed_refs, seen_calls = {}, set()
    executed, parent, repairing = 0, None, False
    for number in range(1, MAX_ROUNDS + 1):
        context.check()
        identifier = context.llm_recorder.start(
            snapshot,
            number,
            parent,
            agent_name="staff_assistant",
            purpose="repair" if repairing else "tool_selection",
        )
        observed = CallContext(context, context.llm_recorder, identifier)
        response = None
        try:
            # Reserve the final round for the output contract; it performs no reads/writes.
            tools = (
                [final_tool]
                if number == MAX_ROUNDS or executed >= MAX_TOOLS
                else [*read_tools, final_tool]
            )
            response = provider.request_tools(
                snapshot, messages, observed, tools, tool_choice="required"
            )
            observed.record_response({})
            context.check()
            if not isinstance(response, AIMessage) or not response.tool_calls:
                raise AnswerValidationError("assistant_structured_answer_required", [])
            calls = response.tool_calls
            if any(call["name"] == FINAL_TOOL for call in calls):
                if len(calls) != 1:
                    raise AnswerValidationError("assistant_mixed_answer_tools", [])
                answer = validate_answer(
                    json.dumps(calls[0]["args"], ensure_ascii=False), allowed_refs
                )
                observed.finish("completed", "passed")
                return AssistantResult(
                    answer=answer.answer,
                    references=[allowed_refs[key] for key in answer.reference_ids],
                ).model_dump()
            if number == MAX_ROUNDS or executed + len(calls) > MAX_TOOLS:
                raise AnswerValidationError("assistant_tool_budget_exceeded", [])
            messages.append(response)
            tool_feedback = []
            for call in calls:
                context.check()
                call_id, name = call["id"], call["name"]
                if not call_id or call_id in seen_calls:
                    raise AnswerValidationError("assistant_duplicate_tool_call", [])
                seen_calls.add(call_id)
                executed += 1
                try:
                    if name not in CONTRACTS:
                        raise AnswerValidationError("assistant_unknown_tool", [])
                    CONTRACTS[name][0].model_validate(call["args"])
                    with tracing_context(enabled=False, parent=False):
                        result = next(t for t in read_tools if t.name == name).invoke(
                            call["args"], config={"callbacks": []}
                        )
                    for ref in result.get("references", []):
                        allowed_refs[ref["id"]] = ref
                except (ValueError, ValidationError) as error:
                    feedback = validation_feedback(error)
                    tool_feedback.extend(feedback)
                    result = {
                        "error": "invalid_tool_arguments",
                        "validation_errors": feedback,
                        "notice": "Use only the supplied tool schema.",
                    }
                messages.append(
                    ToolMessage(
                        content=json.dumps(result, ensure_ascii=False, default=str),
                        tool_call_id=call_id,
                    )
                )
            observed.finish(
                "completed",
                "failed" if tool_feedback else "passed",
                "invalid_model_output" if tool_feedback else None,
                validation_errors=tool_feedback[:20] if tool_feedback else None,
            )
            parent, repairing = None, False
            continue
        except (ValueError, ValidationError) as error:
            feedback = validation_feedback(error)
        except ProviderError as error:
            if error.code != "invalid_model_output":
                observed.finish("failed", "not_run", error.code)
                raise
            feedback = [{"type": "assistant_native_response_invalid", "path": []}]
        except BaseException:
            observed.finish("interrupted", "not_run", "call_interrupted")
            raise
        observed.finish(
            "completed", "failed", "invalid_model_output", validation_errors=feedback
        )
        parent, repairing = identifier, True
        if number == MAX_ROUNDS:
            raise ProviderError("invalid_model_output") from None
        # Discard incomplete local protocol exchanges, retaining the original user/tool context.
        # Complete every returned native call before requesting a corrected answer.
        if isinstance(response, AIMessage):
            if response in messages:
                position = messages.index(response)
                messages = messages[:position]
            messages.append(response)
            for call in response.tool_calls:
                messages.append(
                    ToolMessage(
                        content=json.dumps({"validation_errors": feedback}),
                        tool_call_id=call["id"],
                    )
                )
        messages.append(
            {
                "role": "user",
                "content": render_prompt(
                    REPAIR_PROMPT,
                    validation_errors=feedback,
                    allowed_reference_ids=list(allowed_refs)[:200],
                    output_schema=AssistantAnswer.model_json_schema(),
                ),
            }
        )
    raise ProviderError("invalid_model_output")
