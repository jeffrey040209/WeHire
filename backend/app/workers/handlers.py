"""Code-owned task registry. Request bodies cannot select imports or execute code."""
from dataclasses import dataclass
from typing import Callable

# Module-qualified: evidence -> jobs -> handlers is a cycle; resolve the task at call time.
from app.agents import scorecard_drafting,clarification,matching,recommendation
from app.schemas.matching import MatchingSnapshot, MatchingResult
from app.schemas.review import RecommendationSnapshot, RecommendationResult
from app.schemas.evidence import ExtractionSnapshot, ExtractionResult
from app.schemas.jobs import DemoPayload, DemoResult
from app.schemas.scorecard import GenerationSnapshot, GenerationResult
from app.schemas.questionnaire import QuestionnaireSnapshot,QuestionnaireResult
from app.services import evidence, rag_indexing
from app.schemas.library import IndexSnapshot, IndexResult


class TransientTaskError(Exception):
    pass


class PermanentTaskError(Exception):
    pass


def scorecard(context, payload):
    return scorecard_drafting.draft(context, payload)


class LeaseLost(Exception):
    pass


class TaskTimedOut(Exception):
    pass


class WorkerStopping(Exception):
    pass


def double(context, payload):
    context.wait(payload.delay_seconds)
    if payload.permanent_failure:
        raise PermanentTaskError()
    if context.attempt <= payload.transient_failures:
        raise TransientTaskError()
    return DemoResult(doubled=payload.value * 2).model_dump()


@dataclass(frozen=True)
class TaskDefinition:
    payload_schema: type
    result_schema: type
    execute: Callable


def extract_resume(context, payload):
    return evidence.process(context, payload)


TASKS = {"resume.extract": TaskDefinition(ExtractionSnapshot, ExtractionResult, extract_resume), "demo.double": TaskDefinition(DemoPayload, DemoResult, double),
         "scorecard.generate": TaskDefinition(GenerationSnapshot, GenerationResult, scorecard),
         "scorecard.revise": TaskDefinition(GenerationSnapshot, GenerationResult, scorecard)}

TASKS.update({name: TaskDefinition(QuestionnaireSnapshot,QuestionnaireResult,clarification.draft) for name in ("questionnaire.generate","questionnaire.revise")})

TASKS["resume.match"] = TaskDefinition(MatchingSnapshot, MatchingResult, matching.run)

TASKS["resume.recommend"] = TaskDefinition(RecommendationSnapshot, RecommendationResult, recommendation.run)

def index_document(context, payload):
    return rag_indexing.process(context, payload)


TASKS["library.index"] = TaskDefinition(IndexSnapshot, IndexResult, index_document)


def draft_proposal(context, snapshot):
    return drafting.process(context, snapshot)


from app.services import drafting
from app.schemas.drafting import DraftSnapshot, DraftResult
for name in ("vacancy.generate", "vacancy.revise", "interview.generate", "interview.revise"):
    TASKS[name] = TaskDefinition(DraftSnapshot, DraftResult, draft_proposal)


from app.schemas.salary import ResearchSnapshot, ResearchResult

def salary_research(context, snapshot):
    from app.services.salary import process
    return process(context, snapshot)

TASKS["salary.research"] = TaskDefinition(ResearchSnapshot, ResearchResult, salary_research)
