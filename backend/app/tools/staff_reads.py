"""LangChain tool contracts. Bound execution is supplied by the staff service."""

from langchain_core.tools import StructuredTool
from app.schemas.assistant import (
    VacancyListInput,
    VacancyInput,
    ApplicationInput,
    ApplicationListInput,
    MetricsInput,
    AttachmentListInput,
    CompareInput,
)

CONTRACTS = {
    "get_application_attachments": (
        AttachmentListInput,
        "Show original resume files or DISC/IQ screenshot attachments for an assigned application. "
        "Use for requests to show, view or download files/images, not merely describe results. "
        "Returns all images in the latest submission(s), and latest resume, with pagination. "
        "Set kind=resume/disc/iq/all; include_history=true for earlier versions. "
        "Follow has_more with offset to fetch additional requested files; never say only one exists from a partial page. "
        "No file bytes or file URLs are sent to the model. DISC/IQ are never suitability evidence.",
    ),
    "list_my_vacancies": (
        VacancyListInput,
        "List my assigned vacancies with IDs, status (approved/draft), application count and not-reviewed count. "
        "Use it to resolve an ambiguous vacancy or answer which vacancies need attention. If has_more is true, "
        "call again with next_offset before saying how many vacancies there are.",
    ),
    "get_vacancy_details": (
        VacancyInput,
        "Read an assigned vacancy role, approved criteria and mandatory requirements, plus its unapproved"
        " draft role brief (draft) when one exists.",
    ),
    "list_applications": (
        ApplicationListInput,
        "List applications with their vacancy, AI review category, staff decision and rubric points, filtered by "
        "recommendation and/or decision. Omit vacancy_id to search ALL my assigned vacancies in one call (e.g. "
        "'which applications haven't been reviewed?' -> decision=not_reviewed, no vacancy_id); pass vacancy_id only "
        "when the staff member means one vacancy. Never call it once per vacancy. Follow has_more/next_offset for "
        "more rows. Rows carry no candidate contact details.",
    ),
    "get_application_summary": (
        ApplicationInput,
        "Read one application: vacancy, AI review category, current staff decision, rubric totals and per-criterion "
        "ratings, mandatory-requirement state, resume versions and its latest processing jobs. Never guess an application ID.",
    ),
    "get_screening_evidence": (
        ApplicationInput,
        "Read why each criterion got its rating: explanation, the meaning of the awarded rating, cited resume quotes "
        "with their location, plus the extracted skills, experience, projects and education. Missing evidence is unknown.",
    ),
    "get_eligibility_results": (
        ApplicationInput,
        "Read candidate-reported mandatory answers and met/not_met/unknown states, separate from scores.",
    ),
    "get_recommendation_history": (
        ApplicationInput,
        "Read AI review categories and separately confirmed staff decision history.",
    ),
    "get_processing_status": (
        VacancyInput,
        "Read the latest 20 processing jobs for an assigned vacancy: application, task, status, safe failure reason "
        "and time. For one application's jobs, use get_application_summary.",
    ),
    "get_dashboard_metrics": (
        MetricsInput,
        "Read exact database workload counts and chart data for my assignments over an inclusive Malaysia date range (default 30 days).",
    ),
    "compare_applications": (
        CompareInput,
        "Compare 2-5 assigned applications for the SAME vacancy side by side: AI review category, rubric points, "
        "per-criterion ratings, recommendation strengths/gaps and mandatory-requirement state. "
        "Pass only application IDs the staff member named or that clearly resolve from the conversation; "
        "never pick applications yourself. If they mean more than 5 or it is unclear which, ask. Read-only. "
        "Excludes staff decisions and DISC/IQ. Report differences neutrally; never declare who to hire.",
    ),
    "get_assessment_summary": (
        ApplicationInput,
        "Read separate candidate DISC/IQ results ONLY when explicitly requested: DISC factor levels 1-7 (4 is the midline; "
        "older results give shares), factors above the midline and commentary, "
        "IQ result, and any earlier uploaded reports. A result may be reused from the candidate's other application "
        "within six months. The UI shows the completed DISC profile and IQ curve charts under your answer "
        "automatically, so summarise briefly and do not fetch attachments for them. Never use these for "
        "suitability or ranking.",
    ),
}


def build(execute):
    def wrapper(name):
        return lambda **kwargs: execute(name, kwargs)

    return [
        StructuredTool.from_function(
            name=name, description=description, args_schema=schema, func=wrapper(name)
        )
        for name, (schema, description) in CONTRACTS.items()
    ]
