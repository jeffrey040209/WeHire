"""Code-owned task registry. Request bodies cannot select imports or execute code."""
from dataclasses import dataclass
from typing import Callable
from app.schemas.jobs import DemoPayload, DemoResult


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


TASKS = {"demo.double": TaskDefinition(DemoPayload, DemoResult, double)}
