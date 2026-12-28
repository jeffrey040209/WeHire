"""Code-owned task registry. Request bodies cannot select imports or execute code."""
from dataclasses import dataclass
from typing import Callable

from app.agents import clarification, matching, quality_validation, recommendation, scorecard_drafting
from app.schemas.disc_report import DiscReportSnapshot, DiscReportResult
from app.schemas.disc_fit import DiscFitSnapshot, DiscFitResult
from app.schemas.interview_prep import PrepSnapshot, PrepResult
from app.schemas.interview_questions import QuestionsSnapshot, QuestionsResult
from app.schemas.discovery import DiscoveryTask, DiscoveryRetrievalResult, DiscoveryEvaluationResult
from app.schemas.candidate_discovery import CandidateIndexSnapshot, CandidateIndexResult
from app.schemas.assistant import AssistantSnapshot, AssistantResult
from app.schemas.assessment import AssessmentResult, AssessmentSnapshot
from app.schemas.drafting import DraftResult, DraftSnapshot
from app.schemas.evidence import ExtractionResult, ExtractionSnapshot
from app.schemas.jobs import DemoPayload, DemoResult
from app.schemas.job_ad_import import ImportResult, ImportSnapshot
from app.schemas.library import IndexResult, IndexSnapshot
from app.schemas.matching import MatchingResult, MatchingSnapshot
from app.schemas.quality import QualityResult, QualitySnapshot
from app.schemas.questionnaire import QuestionnaireResult, QuestionnaireSnapshot
from app.schemas.review import RecommendationResult, RecommendationSnapshot
from app.schemas.salary import MarketResult, MarketSnapshot, ResearchResult, ResearchSnapshot
from app.schemas.scorecard import GenerationResult, GenerationSnapshot
# Module-qualified imports avoid resolving service functions during circular imports.
from app.services import discovery, candidate_discovery, evidence, rag_indexing, drafting, salary, assessments, assistant, disc_reports, disc_fit, job_ad_import, interview_prep, interview_questions, scorecards


class TransientTaskError(Exception):
    pass


class PermanentTaskError(Exception):
    pass


class LeaseLost(Exception):
    pass


class TaskTimedOut(Exception):
    pass


class WorkerStopping(Exception):
    pass


@dataclass(frozen=True)
class TaskDefinition:
    payload_schema: type
    result_schema: type
    execute: Callable


def scorecard(context, payload):
    return scorecards.process(context, payload)


def double(context, payload):
    context.wait(payload.delay_seconds)
    if payload.permanent_failure:
        raise PermanentTaskError()
    if context.attempt <= payload.transient_failures:
        raise TransientTaskError()
    return DemoResult(doubled=payload.value * 2).model_dump()


def extract_resume(context, payload):
    return evidence.process(context, payload)


def index_document(context, payload):
    return rag_indexing.process(context, payload)


def draft_proposal(context, snapshot):
    return drafting.process(context, snapshot)


def salary_research(context, snapshot):
    return salary.process(context, snapshot)


def market_salary(context, snapshot):
    return salary.process_market(context, snapshot)


def interpret_assessment(context, payload):
    return assessments.process(context, payload)


TASKS = {
    "disc.explain": TaskDefinition(DiscReportSnapshot, DiscReportResult, lambda context, snapshot: disc_reports.process(context,snapshot)),
    "disc.fit": TaskDefinition(DiscFitSnapshot, DiscFitResult, lambda context, snapshot: disc_fit.process(context,snapshot)),
    "interview.prep": TaskDefinition(PrepSnapshot, PrepResult, lambda context, snapshot: interview_prep.process(context,snapshot)),
    "interview.questions": TaskDefinition(QuestionsSnapshot, QuestionsResult, lambda context, snapshot: interview_questions.process(context,snapshot)),
    "discovery.retrieve": TaskDefinition(DiscoveryTask, DiscoveryRetrievalResult, lambda context, task: discovery.retrieve_process(context, task)),
    "discovery.evaluate": TaskDefinition(DiscoveryTask, DiscoveryEvaluationResult, lambda context, task: discovery.evaluate_process(context, task)),
    "candidate.index": TaskDefinition(CandidateIndexSnapshot, CandidateIndexResult, lambda context, snapshot: candidate_discovery.process(context, snapshot)),
    "assistant.chat": TaskDefinition(AssistantSnapshot, AssistantResult, lambda context, snapshot: assistant.process(context, snapshot)),
    "resume.extract": TaskDefinition(ExtractionSnapshot, ExtractionResult, extract_resume),
    "demo.double": TaskDefinition(DemoPayload, DemoResult, double),
    "scorecard.generate": TaskDefinition(GenerationSnapshot, GenerationResult, scorecard),
    "scorecard.revise": TaskDefinition(GenerationSnapshot, GenerationResult, scorecard),
    **{
        name: TaskDefinition(QuestionnaireSnapshot, QuestionnaireResult, clarification.draft)
        for name in ("questionnaire.generate", "questionnaire.revise")
    },
    "resume.match": TaskDefinition(MatchingSnapshot, MatchingResult, matching.run),
    # The same scoring against another level, kept as a comparison only (services/matching.finish_comparison).
    "resume.compare": TaskDefinition(MatchingSnapshot, MatchingResult, matching.run),
    "resume.recommend": TaskDefinition(RecommendationSnapshot, RecommendationResult, recommendation.run),
    "resume.validate": TaskDefinition(QualitySnapshot, QualityResult, quality_validation.run),
    "library.index": TaskDefinition(IndexSnapshot, IndexResult, index_document),
    **{
        name: TaskDefinition(DraftSnapshot, DraftResult, draft_proposal)
        for name in (
            "vacancy.generate",
            "vacancy.revise",
            "interview.generate",
            "interview.revise",
        )
    },
    "salary.research": TaskDefinition(ResearchSnapshot, ResearchResult, salary_research),
    "salary.market": TaskDefinition(MarketSnapshot, MarketResult, market_salary),
    "assessment.interpret": TaskDefinition(AssessmentSnapshot, AssessmentResult, interpret_assessment),
    "vacancy.import_ad": TaskDefinition(ImportSnapshot, ImportResult, lambda context, snapshot: job_ad_import.process(context, snapshot)),
}
