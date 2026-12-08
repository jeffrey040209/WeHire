"""LangChain tool contracts. Bound execution is supplied by the staff service."""

from langchain_core.tools import StructuredTool
from app.schemas.assistant import (
    PageInput,
    VacancyInput,
    ApplicationInput,
    ApplicationListInput,
    MetricsInput,
)

CONTRACTS = {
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
