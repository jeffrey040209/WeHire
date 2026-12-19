"""Action proposal contracts. Each tool only prepares a card; staff confirmation executes it."""

from langchain_core.tools import StructuredTool
from app.schemas.drafting import DEFAULT_INTERVIEW_QUESTION_COUNT
from app.schemas.assistant import (
    DecisionProposalInput,
    ReassessInput,
    InterviewQuestionsInput,
    VacancyRevisionInput,
    SalaryResearchInput,
    VacancyInput,
)

_CARD = (" Saves nothing: it returns a confirmation card that staff review and click Confirm on. "
    "Never tell staff the action is done.")

ACTION_CONTRACTS = {
    "record_decision": (
        DecisionProposalInput,
        "Prepare a shortlist/hold/reject decision card for ONE assigned application." + _CARD +
        " Set outcome only when the staff member's latest message explicitly names it for this application;"
        " otherwise omit it so staff choose on the card. remark: only the staff member's own stated reason,"
        " briefly; omit it if they gave none.",
    ),
    "reassess_matching": (
        ReassessInput,
        "Prepare a card to re-run AI screening for ONE application." + _CARD +
        " scope=matching re-scores the latest resume against the pinned scorecard (the recommendation follows);"
        " scope=recommendation only regenerates the review category from the current matching result.",
    ),
    "draft_interview_questions": (
        InterviewQuestionsInput,
        "Prepare a card to generate interview questions for ONE application's approved role." + _CARD +
        f" question_count defaults to {DEFAULT_INTERVIEW_QUESTION_COUNT}. instruction (e.g. 'focus on API debugging') only revises an existing"
        " question set; leave it empty for a first set.",
    ),
    "revise_vacancy_draft": (
        VacancyRevisionInput,
        "Prepare a card that asks the AI to revise an existing UNAPPROVED vacancy draft." + _CARD +
        " Approved versions never change. The revision is a proposal staff still review and apply in the"
        " vacancy studio. instruction: the staff member's requested change, faithfully and concisely.",
    ),
    "start_salary_research": (
        SalaryResearchInput,
        "Prepare a card to research public market salary for an assigned vacancy (vacancy_id) or for any"
        " role title staff name (role_title, with seniority and, if stated, location/employment_type; location"
        " defaults to Malaysia). Pass exactly one of vacancy_id or role_title." + _CARD +
        " It searches public websites. Pass experience_min/max, currency or period only when staff stated"
        " them; otherwise omit them and the card uses saved or default values for staff to adjust.",
    ),
    "find_potential_candidates": (
        VacancyInput,
        "Prepare a card to search past applicants in my other assigned vacancies for potential fits to an"
        " approved vacancy (up to 5 AI evaluations)." + _CARD,
    ),
}


def build(execute):
    def wrapper(name):
        return lambda **kwargs: execute(name, kwargs)

    return [
        StructuredTool.from_function(
            name=name, description=description, args_schema=schema, func=wrapper(name)
        )
        for name, (schema, description) in ACTION_CONTRACTS.items()
    ]
