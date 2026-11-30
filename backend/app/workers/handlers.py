"""Code-owned task registry. Request bodies cannot select imports or execute code."""
from dataclasses import dataclass
from typing import Callable
from app.schemas.jobs import DemoPayload, DemoResult


class TransientTaskError(Exception):
    pass


class PermanentTaskError(Exception):
    pass


def scorecard(context, payload):
    from app.agents.scorecard_drafting import draft
    return draft(context, payload)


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


from app.schemas.scorecard import GenerationSnapshot, GenerationResult

def extract_resume(context, payload):
    from app.services.evidence import process
    return process(context, payload)

from app.schemas.evidence import ExtractionSnapshot, ExtractionResult

TASKS = {"resume.extract": TaskDefinition(ExtractionSnapshot, ExtractionResult, extract_resume), "demo.double": TaskDefinition(DemoPayload, DemoResult, double),
         "scorecard.generate": TaskDefinition(GenerationSnapshot, GenerationResult, scorecard),
         "scorecard.revise": TaskDefinition(GenerationSnapshot, GenerationResult, scorecard)}
