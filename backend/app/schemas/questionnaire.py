"""Current questionnaire contracts; candidate answers are deliberately out of scope."""
from app.schemas.stored_ai import RetiredRepairCompatibility
from typing import Literal
from pydantic import Field, model_validator
from pydantic_core import PydanticCustomError
from app.schemas.vacancy import Input, RoleBriefInput, RuleInput

class MandatoryRule(RuleInput):
    rule_id: int = Field(gt=0, strict=True)

class Question(Input):
    rule_id: int = Field(gt=0, strict=True)
    question: str = Field(min_length=1, max_length=1000)
    # Old single-question snapshots/results remain readable as an all-of-one group.
    combination: Literal["all", "any"] = "all"

class ReviewFlag(Input):
    rule_id: int = Field(gt=0, strict=True)
    reason: str = Field(min_length=1, max_length=1000)

class QuestionnaireDraft(Input):
    questions: list[Question] = Field(max_length=250)
    review_flags: list[ReviewFlag] = Field(max_length=50)

    @model_validator(mode="before")
    @classmethod
    def explicit_policy_for_split_rules(cls,data):
        if isinstance(data,dict) and isinstance(data.get("questions"),list):
            questions=data["questions"]
            ids=[item.get("rule_id") for item in questions if isinstance(item,dict)]
            for item in questions:
                if isinstance(item,dict) and ids.count(item.get("rule_id"))>1 and "combination" not in item:
                    raise PydanticCustomError("missing_combination","Split rules need an explicit all/any policy on every question")
        return data

    @model_validator(mode="after")
    def validate_rule_groups(self):
        flags=[item.rule_id for item in self.review_flags]
        if len(flags)!=len(set(flags)):
            raise PydanticCustomError("duplicate_review_flag","Each flagged rule may have only one review flag")
        groups={}
        for item in self.questions:
            groups.setdefault(item.rule_id,[]).append(item)
        if set(flags)&set(groups):
            raise PydanticCustomError("rule_question_flag_conflict","A rule cannot have questions and a review flag")
        for questions in groups.values():
            if len(questions)>5:
                raise PydanticCustomError("rule_question_limit","Each rule may have at most five atomic questions")
            if len({item.combination for item in questions})!=1:
                raise PydanticCustomError("mixed_combination","All questions for one rule must use the same combination policy")
            texts=[" ".join(item.question.casefold().split()) for item in questions]
            if len(texts)!=len(set(texts)):
                raise PydanticCustomError("duplicate_question","Duplicate questions for one rule are not allowed")
        return self

class GenerationRequest(Input):
    parent_questionnaire_id: int | None = Field(default=None, gt=0, strict=True)
    instruction: str = Field(default="", max_length=4000)

    @model_validator(mode="after")
    def revision_pair(self):
        if bool(self.parent_questionnaire_id)!=bool(self.instruction):
            raise ValueError("Revision needs a parent questionnaire and instruction")
        return self

class PublishRequest(Input):
    review_confirmed: Literal[True]

class QuestionnaireSnapshot(Input, RetiredRepairCompatibility):
    configuration_id: int = Field(gt=0, strict=True)
    source_revision: int = Field(gt=0, strict=True)
    rules: list[MandatoryRule] = Field(min_length=1, max_length=50)
    role_context: RoleBriefInput
    parent_questionnaire_id: int | None = Field(default=None, gt=0, strict=True)
    instruction: str = Field(default="", max_length=4000)
    previous_draft: QuestionnaireDraft | None = None
    provider: Literal["alibaba"] = "alibaba"
    model: str = Field(min_length=1, max_length=100)
    base_url: str = Field(min_length=1, max_length=500)
    temperature: float | None = Field(default=None, ge=0, lt=2, allow_inf_nan=False)
    max_tokens: int = Field(default=8000, ge=1, le=32768, strict=True)
    timeout_seconds: int = Field(ge=1, le=300, strict=True)


    @model_validator(mode="after")
    def input_consistency(self):
        ids=[rule.rule_id for rule in self.rules]
        if len(ids)!=len(set(ids)):
            raise ValueError("Duplicate input rule IDs")
        if bool(self.parent_questionnaire_id)!=bool(self.instruction) or bool(self.parent_questionnaire_id)!=(self.previous_draft is not None):
            raise ValueError("Incomplete revision snapshot")
        if self.previous_draft is not None:
            validate_coverage(self.previous_draft,self.rules)
        return self

class QuestionnaireResult(Input):
    configuration_id: int = Field(gt=0, strict=True)
    source_revision: int = Field(gt=0, strict=True)
    draft: QuestionnaireDraft
    provider: Literal["alibaba"]
    model: str = Field(min_length=1, max_length=100)
    model_calls: int = Field(ge=1, le=3, strict=True)
    questionnaire_id: int | None = Field(default=None, gt=0, strict=True)
    stale_at_completion: bool = False


def validate_coverage(draft,rules):
    expected={item.rule_id for item in rules}
    actual={item.rule_id for item in draft.questions+draft.review_flags}
    if actual-expected:
        raise ValueError("unknown_rule_id")
    if expected-actual:
        raise ValueError("missing_rule_id")
