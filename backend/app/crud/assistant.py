"""Private conversation persistence; callers own transactions."""

from sqlalchemy import select, text
from app.models.assistant import (
    AssistantConversation,
    AssistantMessage,
    AssistantToolCall,
)
from app.models import ProcessingJob


def conversation(db, identifier, owner_id, *, lock=False):
    query = select(AssistantConversation).where(
        AssistantConversation.id == identifier,
        AssistantConversation.owner_id == owner_id,
    )
    return db.scalar(query.with_for_update() if lock else query)


def conversations(db, owner_id, limit, offset):
    return list(
        db.scalars(
            select(AssistantConversation)
            .where(AssistantConversation.owner_id == owner_id)
            .order_by(AssistantConversation.id.desc())
            .limit(limit)
            .offset(offset)
        )
    )


def add_conversation(db, owner_id):
    row = AssistantConversation(owner_id=owner_id)
    db.add(row)
    db.flush()
    return row


def messages(db, identifier, limit=50, before_id=None):
    query = select(AssistantMessage).where(
        AssistantMessage.conversation_id == identifier
    )
    if before_id is not None:
        query = query.where(AssistantMessage.id < before_id)
    return list(
        reversed(
            list(db.scalars(query.order_by(AssistantMessage.id.desc()).limit(limit)))
        )
    )


def message(db, identifier):
    return db.get(AssistantMessage, identifier)


def receipt(db, identifier, key):
    return db.scalar(
        select(AssistantMessage)
        .where(
            AssistantMessage.conversation_id == identifier,
            AssistantMessage.idempotency_key == key,
        )
        .execution_options(include_deleted=True)
    )


def active_job(db, identifier):
    return db.scalar(
        select(ProcessingJob)
        .where(
            ProcessingJob.task_type == "assistant.chat",
            ProcessingJob.payload["conversation_id"].as_integer() == identifier,
            ProcessingJob.status.in_(["queued", "running"]),
        )
        .limit(1)
    )


def add_message(db, **values):
    row = AssistantMessage(**values)
    db.add(row)
    db.flush()
    return row


def answer_for_job(db, identifier):
    return db.scalar(
        select(AssistantMessage).where(AssistantMessage.job_id == identifier)
    )


def tool_call(db, **values):
    row = AssistantToolCall(**values)
    db.add(row)
    db.flush()
    return row


def tool_calls(db, job_id):
    return list(
        db.scalars(
            select(AssistantToolCall)
            .where(AssistantToolCall.job_id == job_id)
            .order_by(AssistantToolCall.id)
            .limit(24)
        )
    )


def prepare_read(db, milliseconds):
    """Restrict a fresh worker read transaction; no commit or rollback here."""
    if db.bind.dialect.name == "postgresql":
        db.execute(text("SET TRANSACTION READ ONLY"))
        db.execute(
            text("SELECT set_config('statement_timeout', :timeout, true)"),
            {"timeout": str(milliseconds)},
        )


def latest_job(db, identifier):
    return db.scalar(
        select(ProcessingJob)
        .where(
            ProcessingJob.task_type == "assistant.chat",
            ProcessingJob.payload["conversation_id"].as_integer() == identifier,
        )
        .order_by(ProcessingJob.id.desc())
        .limit(1)
    )
