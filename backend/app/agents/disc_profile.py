"""One accounted provider call for commentary; no score calculation or repair call."""
import re
from app.agents.assessment_common import request
from app.agents.model_client import AlibabaProvider
from app.prompts.disc_profile import SYSTEM_PROMPT, USER_PROMPT
from app.prompts.rendering import render_prompt
from app.schemas.disc_report import DiscCommentary, DiscReportResult, DiscFactorValidationError


def allowed_factors(scores):
    """Leading two factors, preserving every tie at either included rank."""
    if scores is None:
        return ["D", "I", "S", "C"]
    allowed = []
    for group in scores["rank_groups"]:
        allowed.extend(factor for factor in group if factor not in allowed)
        if len(allowed) >= 2:
            break
    return allowed


def commentary_schema(scores):
    """Give the model the same per-result factor contract as the validator."""
    schema = DiscCommentary.model_json_schema()
    # Retain read compatibility in Pydantic, but do not ask the model for hidden legacy prose.
    for name in ("work_preferences", "reflection_questions"):
        schema["properties"].pop(name, None)
    schema["$defs"]["CareerExploration"]["properties"].pop("activities", None)
    factors = schema["$defs"]["CareerExploration"]["properties"]["factors"]
    allowed = allowed_factors(scores)
    factors["items"] = {"type": "string", "enum": allowed}
    factors["uniqueItems"] = True
    factors["minItems"] = 2
    factors["maxItems"] = 2
    return schema


def validate_commentary(commentary, scores=None):
    content = commentary.model_dump_json()
    if re.search(r"https?://|www\.|<[^>]+>|\d+(?:\.\d+)?\s*%", content, re.I):
        raise ValueError("invalid_model_output")
    allowed = set(allowed_factors(scores))
    for group_index, group in enumerate(commentary.career_exploration):
        seen = set()
        for factor_index, factor in enumerate(group.factors):
            if factor not in allowed:
                raise DiscFactorValidationError("disc_factor_not_allowed", group_index, factor_index)
            if factor in seen:
                raise DiscFactorValidationError("disc_duplicate_factor", group_index, factor_index)
            seen.add(factor)
    return commentary


def run(context, snapshot, *, provider=None):
    context.check()
    messages = [{"role":"system","content":SYSTEM_PROMPT},
        {"role":"user","content":render_prompt(USER_PROMPT, scores=snapshot.scores, allowed_factors=allowed_factors(snapshot.scores), schema=commentary_schema(snapshot.scores))}]
    value, calls = request(context, snapshot, provider or AlibabaProvider(), messages,
        DiscCommentary, "disc_profile", 1, validate=lambda value:validate_commentary(value,snapshot.scores))
    return DiscReportResult(submission_id=snapshot.submission_id, method_id=snapshot.method_id,
        commentary=value, model_calls=calls).model_dump(mode="json")
