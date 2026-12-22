"""Every agent prompt spells out its reply's outer shape, and the keys it names match the backend schema."""
import pytest
from app.prompts import (assessment, clarification, disc_fit, disc_profile, evidence_extraction, experience_relevance,
    interview_drafting, job_ad_import, matching, quality_validation, recommendation, resume_ocr, salary_research,
    scorecard_drafting, staff_assistant, vacancy_drafting)
from app.prompts.output_shape import keys_line, reply_shape
from app.schemas.assessment import Explanation, ReportExtraction
from app.schemas.assistant import AssistantAnswer
from app.schemas.disc_fit import DiscRoleFit
from app.schemas.disc_report import DiscCommentary
from app.schemas.drafting import InterviewProposal, VacancyModelProposal
from app.schemas.evidence import ExtractionOutput, RelevanceOutput
from app.schemas.job_ad_import import ImportedAd
from app.schemas.matching import MatchingOutput
from app.schemas.ocr import Transcription
from app.schemas.quality import QualityOutput
from app.schemas.questionnaire import QuestionnaireDraft
from app.schemas.review import Recommendation
from app.schemas.salary import Interpretation
from app.schemas.scorecard import ExternalProposal, Proposal

CASES = [
    (scorecard_drafting.system_prompt(is_external=False, multi_level=True), Proposal, ()),
    (scorecard_drafting.system_prompt(is_external=True, multi_level=False), ExternalProposal, ()),
    (resume_ocr.system_prompt(), Transcription, ()),
    (evidence_extraction.system_prompt(), ExtractionOutput, ()),
    (experience_relevance.SYSTEM_PROMPT, RelevanceOutput, ()),
    (matching.SYSTEM_PROMPT, MatchingOutput, ()),
    (recommendation.SYSTEM_PROMPT, Recommendation, ()),
    (quality_validation.SYSTEM_PROMPT, QualityOutput, ()),
    (clarification.SYSTEM_PROMPT, QuestionnaireDraft, ()),
    (disc_fit.SYSTEM_PROMPT, DiscRoleFit, ()),
    (disc_profile.SYSTEM_PROMPT, DiscCommentary, ("work_preferences", "reflection_questions")),
    (job_ad_import.SYSTEM_PROMPT, ImportedAd, ()),
    (salary_research.SYSTEM_PROMPT, Interpretation, ()),
    (vacancy_drafting.SYSTEM_PROMPT, VacancyModelProposal, ("skill_tags",)),
    (interview_drafting.SYSTEM_PROMPT, InterviewProposal, ()),
    (assessment.OCR_SYSTEM, ReportExtraction, ()),
    (assessment.EXPLAIN_SYSTEM, Explanation, ()),
]


@pytest.mark.parametrize("prompt,model,omit", CASES, ids=[case[1].__name__ for case in CASES])
def test_prompt_names_the_single_object_reply_and_its_exact_keys(prompt, model, omit):
    assert prompt.count("Reply shape: exactly ONE JSON object") == 1
    assert "Never a JSON array at the top level" in prompt
    for key in model.model_json_schema()["properties"]:
        assert (f" {key} (" in prompt) is (key not in omit), key


def test_assistant_final_answer_keys_match_and_keep_the_prompt_a_valid_template():
    for key in AssistantAnswer.model_json_schema()["properties"]:
        assert f" {key} (" in staff_assistant.SYSTEM_PROMPT
    assert "{" not in keys_line(AssistantAnswer) and "{" not in reply_shape(Recommendation)


def test_shape_line_reads_types_from_the_schema():
    line = keys_line(Interpretation)
    assert "proposal (object or null)" in line and "limitations (array of strings)" in line
    assert "text (string or null)" in keys_line(Transcription) and "readable (boolean)" in keys_line(Transcription)
    assert keys_line(MatchingOutput, {"criteria": "one row each"}) == "criteria (array of objects): one row each"


USER_PROMPTS = [
    (recommendation.PROMPT, Recommendation, ()), (matching.PROMPT, MatchingOutput, ()),
    (quality_validation.PROMPT, QualityOutput, ()), (evidence_extraction.PROMPT, ExtractionOutput, ()),
    (scorecard_drafting.PROMPT, Proposal, ()), (interview_drafting.PROMPT, InterviewProposal, ()),
    (vacancy_drafting.PROMPT, VacancyModelProposal, ("skill_tags",)), (clarification.PROMPT, QuestionnaireDraft, ()),
    (experience_relevance.PROMPT, RelevanceOutput, ()), (salary_research.PROMPT, Interpretation, ()),
    (resume_ocr.PROMPT, Transcription, ()), (disc_fit.USER_PROMPT, DiscRoleFit, ()),
    (disc_profile.USER_PROMPT, DiscCommentary, ("work_preferences", "reflection_questions")),
    (job_ad_import.USER_PROMPT, ImportedAd, ()), (assessment.OCR_PROMPT, ReportExtraction, ()),
    (assessment.EXPLAIN_PROMPT, Explanation, ()),
]


@pytest.mark.parametrize("prompt,model,omit", USER_PROMPTS, ids=[case[1].__name__ for case in USER_PROMPTS])
def test_user_message_ends_with_the_task_and_its_keys_after_the_data(prompt, model, omit):
    # job 848: after 18k tokens of rubric data the model answered in the shape of that data.
    last = prompt.rstrip().rsplit("\n", 1)[-1]
    assert last.startswith("Now write ") and "not an array and not a copy of the data above" in last
    keys = [key for key in model.model_json_schema()["properties"] if key not in omit]
    assert last.endswith(f"top-level keys are: {', '.join(keys)}.") and "{" not in last
