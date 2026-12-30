"""Private conversation persistence; callers own transactions."""

from sqlalchemy import func, select, text
from app.models.assistant import (
    AssistantConversation,
    AssistantMessage,
    AssistantToolCall,
    AssistantAction,
)
from app.models import ProcessingJob


def conversation(db, identifier, owner_id, *, lock=False):
    query = select(AssistantConversation).where(
        AssistantConversation.id == identifier,
        AssistantConversation.owner_id == owner_id,
    )
    return db.scalar(query.with_for_update() if lock else query)


def conversations(db, owner_id, limit, offset):
    """The owner's conversations, most recently active first, as (conversation, last message time, first question)."""
    last = (select(AssistantMessage.conversation_id, func.max(AssistantMessage.created_at).label("last_at"))
            .where(AssistantMessage.deleted_at.is_(None)).group_by(AssistantMessage.conversation_id).subquery())
    first = (select(func.min(AssistantMessage.id).label("message_id"), AssistantMessage.conversation_id)
             .where(AssistantMessage.role == "user", AssistantMessage.deleted_at.is_(None))
             .group_by(AssistantMessage.conversation_id).subquery())
    question = select(AssistantMessage.content).where(AssistantMessage.id == first.c.message_id).scalar_subquery()
    rows = db.execute(
        select(AssistantConversation, last.c.last_at, question.label("question"))
        .outerjoin(last, last.c.conversation_id == AssistantConversation.id)
        .outerjoin(first, first.c.conversation_id == AssistantConversation.id)
        .where(AssistantConversation.owner_id == owner_id)
        .order_by(func.coalesce(last.c.last_at, AssistantConversation.created_at).desc(), AssistantConversation.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return [tuple(row) for row in rows]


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


def stopped_message_ids(db, identifier):
    """User messages in a conversation whose answer staff stopped."""
    return {
        job.payload.get("message_id")
        for job in db.scalars(
            select(ProcessingJob).where(
                ProcessingJob.task_type == "assistant.chat",
                ProcessingJob.payload["conversation_id"].as_integer() == identifier,
                ProcessingJob.failure_code == "cancelled",
            )
        )
    }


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


def add_action(db, **values):
    row = AssistantAction(**values)
    db.add(row)
    db.flush()
    return row


def action(db, identifier, owner_id, *, lock=False):
    query = select(AssistantAction).where(
        AssistantAction.id == identifier, AssistantAction.owner_id == owner_id
    )
    return db.scalar(query.with_for_update() if lock else query)


def actions_for(db, message_ids):
    if not message_ids:
        return []
    return list(
        db.scalars(
            select(AssistantAction)
            .where(AssistantAction.message_id.in_(message_ids))
            .order_by(AssistantAction.message_id, AssistantAction.position)
        )
    )


def decision_actions(db, application_id):
    """Decision IDs that staff confirmed from an assistant card, for history labels."""
    rows = db.scalars(
        select(AssistantAction).where(
            AssistantAction.application_id == application_id,
            AssistantAction.tool == "record_decision",
            AssistantAction.status == "confirmed",
        )
    )
    return {row.result.get("decision_id") for row in rows if row.result}
