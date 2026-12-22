"""Bounded native tool loop; no database queries or recruitment mutations.

Action tools only return proposals. They are persisted as confirmation cards with the answer and
execute solely when the owning staff member confirms them through the API.
"""

import json
import re
from pydantic import ValidationError
from langsmith import tracing_context
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import StructuredTool
from app.prompts.correction import CORRECTION
from app.agents.model_client import AlibabaProvider, CallContext, ProviderError
from app.prompts.staff_assistant import SYSTEM_PROMPT
from app.prompts.rendering import render_prompt
from app.schemas.assistant import AssistantAnswer, AssistantResult
from app.tools.staff_reads import build, CONTRACTS
from app.tools.staff_actions import build as build_actions, ACTION_CONTRACTS

MAX_ROUNDS = 5
MAX_TOOLS = 8
MAX_ACTIONS = 5


SAFE_FIELDS = frozenset(
    {
        "kind",
        "answer",
        "reference_ids",
        "limit",
        "offset",
        "vacancy_id",
        "application_id",
        "include_history",
        "recommendation",
        "decision",
        "start_date",
        "end_date",
        "application_ids",
        "outcome",
        "remark",
        "scope",
        "question_count",
        "instruction",
        "experience_min",
        "experience_max",
        "currency",
        "period",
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


def conversational(answer, consulted):
    """A short reply with no figures, written before any tool was consulted, can hold no database finding
    (greetings, thanks, "how can I help?"). Models sometimes label these factual; they are clarifications."""
    return not consulted and len(answer.answer) <= 300 and not re.search(r"\d", answer.answer)


_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)|https?://\S+")


def validate_answer(content, allowed_refs, *, prepared_card=False, consulted=True, lenient=False):
    """Settle a staff answer instead of failing the turn: a repeated reference is kept once, a reference to no
    record the tools returned this turn is dropped (it was never shown) and links are removed (a Markdown link
    keeps its text). A "factual" answer left with no verified reference is first sent back once to cite or
    rephrase (lenient=False); on that correction (lenient=True) it is shown as a clarification, so nothing
    unverified is ever presented as a database finding."""
    answer = AssistantAnswer.model_validate_json(content)
    kept = [identifier for identifier in dict.fromkeys(answer.reference_ids) if identifier in allowed_refs]
    if kept != answer.reference_ids:
        answer = answer.model_copy(update={"reference_ids": kept})
    # A reply about a card prepared this turn is grounded by the card itself; a market salary card
    # has no vacancy or application to cite.
    if answer.kind == "factual" and not answer.reference_ids and not prepared_card:
        if not lenient and not conversational(answer, consulted):
            raise AnswerValidationError("assistant_references_required", ["reference_ids"])
        answer = answer.model_copy(update={"kind": "clarification"})
    # A clarification may cite the verified records it asks staff to choose between (for example
    # "which of these vacancies?"). An unsupported-request reply makes no claims, so any citations
    # are dropped instead of failing the whole turn.
    if answer.kind == "unsupported" and answer.reference_ids:
        answer = answer.model_copy(update={"reference_ids": []})
    if _LINK.search(answer.answer):
        text = re.sub(r"[ \t]{2,}", " ", _LINK.sub(lambda m: m.group(1) or "", answer.answer)).strip()
        if not text:
            raise AnswerValidationError("assistant_links_not_allowed", ["answer"])
        answer = answer.model_copy(update={"answer": text})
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
                max_actions=MAX_ACTIONS,
            ),
        },
        *history,
    ]
    read_tools = [*build(execute), *build_actions(execute)]
    final_tool = answer_tool()
    allowed_refs, seen_calls, proposals = {}, set(), {}
    executed = 0
    corrected = False
    rounds = 0
    number = 0
    # Up to MAX_ROUNDS rounds, plus one correction round after an unusable reply; that round and the last
    # regular round offer only the final-answer tool.
    while rounds < MAX_ROUNDS:
        rounds += 1
        number += 1
        repairing = corrected and rounds == MAX_ROUNDS
        last = rounds >= MAX_ROUNDS
        context.check()
        identifier = context.llm_recorder.start(
            snapshot,
            number,
            None,
            agent_name="staff_assistant",
            purpose="repair" if repairing else "tool_selection",
        )
        observed = CallContext(context, context.llm_recorder, identifier)
        response = None
        try:
            # Reserve the final round for the output contract; it performs no reads/writes.
            tools = (
                [final_tool]
                if last or executed >= MAX_TOOLS
                else [*read_tools, final_tool]
            )
            response = provider.request_tools(
                snapshot, messages, observed, tools, tool_choice="required"
            )
            observed.record_response({})
            context.check()
            if not isinstance(response, AIMessage):
                raise AnswerValidationError("assistant_structured_answer_required", [])
            calls = response.tool_calls
            # A plain-text reply with no tool call is read as a clarification with no references; it can
            # present nothing as a verified finding.
            if not calls and isinstance(response.content, str) and response.content.strip():
                calls = [{"id": f"text-{number}", "name": FINAL_TOOL, "args": {"kind": "clarification",
                    "answer": response.content.strip(), "reference_ids": []}}]
            if not calls:
                raise AnswerValidationError("assistant_structured_answer_required", [])
            final = next((call for call in calls if call["name"] == FINAL_TOOL), None)
            if final is not None:
                # Read calls sent alongside the final answer are not run: the answer can only cite what the
                # tools returned in earlier rounds.
                answer = validate_answer(
                    json.dumps(final["args"], ensure_ascii=False), allowed_refs,
                    prepared_card=bool(proposals), consulted=executed > 0, lenient=repairing,
                )
                observed.finish("completed", "passed")
                return AssistantResult(
                    answer=answer.answer,
                    references=[allowed_refs[key] for key in answer.reference_ids
                        if allowed_refs[key].get("type") not in {"attachment", "result"}],
                    attachments=[ref for ref in allowed_refs.values() if ref.get("type") == "attachment"],
                    results=[ref for ref in allowed_refs.values() if ref.get("type") == "result"],
                    actions=list(proposals.values()),
                ).model_dump()
            if last:
                raise AnswerValidationError("assistant_tool_budget_exceeded", [])
            # A call without a usable id gets one, so its result can still be returned to the model.
            for index, call in enumerate(calls):
                if not call.get("id") or call["id"] in seen_calls:
                    call["id"] = f"call-{number}-{index}"
            messages.append(response)
            for call in calls:
                context.check()
                call_id, name = call["id"], call["name"]
                seen_calls.add(call_id)
                contract = CONTRACTS.get(name) or ACTION_CONTRACTS.get(name)
                # Over budget, an unknown tool or arguments that do not fit: the model is told and answers with
                # what it has, instead of the whole turn failing. Nothing is read or written for that call.
                problem = ("tool_budget_reached" if executed >= MAX_TOOLS else "unknown_tool" if contract is None else None)
                if problem is None:
                    try:
                        contract[0].model_validate(call["args"])
                    except ValidationError as invalid:
                        problem = "invalid_arguments: " + ", ".join(".".join(map(str, e["loc"])) or "arguments"
                            for e in invalid.errors(include_input=False, include_url=False)[:5])
                if problem is not None:
                    messages.append(ToolMessage(content=json.dumps({"error": problem}), tool_call_id=call_id))
                    continue
                executed += 1
                with tracing_context(enabled=False, parent=False):
                    result = next(t for t in read_tools if t.name == name).invoke(
                        call["args"], config={"callbacks": []}
                    )
                proposal = result.pop("proposal", None)
                if proposal is not None:
                    # One card per tool and record; a later proposal in the same turn replaces it.
                    slot = (proposal["tool"], proposal["application_id"] or proposal["vacancy_id"])
                    if slot not in proposals and len(proposals) >= MAX_ACTIONS:
                        result = {"error": "action_limit", "reason": f"At most {MAX_ACTIONS} cards per message. "
                            "Ask staff to confirm these first, then continue with the rest."}
                    else:
                        proposals[slot] = proposal
                for ref in result.get("references", []):
                    allowed_refs[ref["id"]] = ref
                # Retain canonical file links server-side; the model sees IDs/metadata only.
                model_result = {**result, "references": [
                    {key: value for key, value in ref.items() if key != "url"} if ref.get("type") == "attachment" else ref
                    for ref in result.get("references", [])]}
                messages.append(
                    ToolMessage(
                        content=json.dumps(model_result, ensure_ascii=False, default=str),
                        tool_call_id=call_id,
                    )
                )
            observed.finish("completed", "passed")
            continue
        # finish() runs inside each handler so error_detail records the active exception's reason
        # (e.g. invalid_tool_calls, missing_tool_call), not just the generic validation type.
        except (ValueError, ValidationError) as error:
            issues = validation_feedback(error)
            observed.finish("completed", "failed", "invalid_model_output", validation_errors=issues)
        except ProviderError as error:
            if error.code != "invalid_model_output":
                observed.finish("failed", "not_run", error.code)
                raise
            issues = [{"type": "assistant_native_response_invalid", "path": []}]
            observed.finish("completed", "failed", "invalid_model_output", validation_errors=issues)
        except BaseException:
            observed.finish("interrupted", "not_run", "call_interrupted")
            raise
        if corrected:
            raise ProviderError("invalid_model_output") from None
        # One correction: the unusable reply is not kept; the model is told what was wrong (no values) and must
        # answer through submit_staff_answer with what it already has, in the very next round.
        corrected = True
        rounds = MAX_ROUNDS - 1
        messages.append(HumanMessage(content=CORRECTION.format(issues=json.dumps(issues))
            + f"\nCall only {FINAL_TOOL} now, citing only reference ids returned by the tools, or ask a clarifying question."))
    raise ProviderError("invalid_model_output")
