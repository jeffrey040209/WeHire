"""LangChain tool contracts. Bound execution is supplied by the staff service."""

from langchain_core.tools import StructuredTool
from app.schemas.assistant import (
    PageInput,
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
        PageInput,
        "List my assigned vacancies, IDs and preparation statuses. Use this to resolve an ambiguous vacancy.",
    ),
    "get_vacancy_details": (
        VacancyInput,
        "Read an assigned vacancy role, approved criteria and mandatory requirements.",
    ),
    "list_applications": (
        ApplicationListInput,
        "List applications for an assigned vacancy, with recommendation/decision filters and bounded pagination.",
    ),
    "get_application_summary": (
        ApplicationInput,
        "Read one application pinned configuration, screening summary and eligibility. Never guess an application ID.",
    ),
    "get_screening_evidence": (
        ApplicationInput,
        "Read saved criterion ratings, calculations, explanations and source passages. Missing evidence is unknown.",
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
        "Read latest bounded processing job statuses and safe failure reasons for an assigned vacancy.",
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
        "Read separate candidate-supplied DISC/IQ reports ONLY when explicitly requested. Never use these for suitability or ranking.",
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
