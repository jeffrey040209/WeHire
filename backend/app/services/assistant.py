"""Private chat lifecycle and read-only tools. Provider calls hold no DB session."""

import json
import time
from sqlalchemy.exc import SQLAlchemyError
from app.services import ai_models
from app.agents import staff_assistant
from app.agents.model_client import configured
from app.core.config import get_settings
from app.core.datetime_display import display_datetime
from app.crud import (
    assistant as store,
    jobs as job_store,
    dashboard as dashboard_store,
    documents as document_store,
)
from app.schemas.assistant import AssistantSnapshot, AssistantResult
from app.services import (
    dashboard,
    assistant_reads,
    audit,
    llm_calls,
    documents,
    vacancies,
    assistant_attachments,
    assistant_actions,
)
from app.tools.staff_reads import CONTRACTS
from app.tools.staff_actions import ACTION_CONTRACTS

# Avoid resolving jobs during registry import; functions access the module at execution time.
from app.services import jobs


def owned(db, user_id, identifier, *, lock=False):
    dashboard.staff(db, user_id)
    row = store.conversation(db, identifier, user_id, lock=lock)
    if row is None:
        raise jobs.JobError(404, "Conversation not found")
    return row


def references_visible(db, user_id, refs):
    dashboard.staff(db, user_id)
    permitted = {v.id for v in dashboard_store.vacancies(db, user_id)}
    for ref in refs:
        if ref.get("type") == "attachment":
            if not assistant_attachments.visible(db, user_id, ref):
                return False
            continue
        if ref.get("type") == "result":
            # Only the canonical descriptor for an application still in scope; the chart itself is
            # loaded from the access-checked staff assessments endpoint.
            app = document_store.application(db, ref.get("application_id")) if isinstance(ref.get("application_id"), int) else None
            if (
                app is None
                or app.vacancy_id not in permitted
                or ref.get("kind") not in {"disc", "iq"}
                or ref != assistant_reads.result_reference(app.id, app.vacancy_id, ref["kind"])
            ):
                return False
            continue
        if ref.get("id") in {"metrics:self", "scope:self"}:
            kind = ref["id"].split(":")[0]
            current = assistant_reads.scope_reference(db, user_id, kind)
            if (
                ref.get("url") != current["url"]
                or ref.get("scope_hash") != current["scope_hash"]
            ):
                return False
            continue
        kind, separator, identifier = str(ref.get("id", "")).partition(":")
        if (
            not separator
            or not identifier.isdigit()
            or ref.get("vacancy_id") not in permitted
        ):
            return False
        vacancy_id = ref["vacancy_id"]
        if kind == "vacancy":
            if (
                int(identifier) != vacancy_id
                or ref.get("url") != f"/staff/vacancies?id={vacancy_id}"
            ):
                return False
        elif kind == "application":
            app = document_store.application(db, int(identifier))
            if (
                app is None
                or app.vacancy_id != vacancy_id
                # Messages saved before application links carried the ID keep the vacancy URL.
                or ref.get("url") not in {
                    assistant_reads.application_url(vacancy_id, app.id),
                    f"/staff/resumes?vacancy_id={vacancy_id}",
                }
            ):
                return False
        else:
            return False
    return True


TITLE_LENGTH = 80


def conversation_view(row, last_at=None, question=None):
    """title: the first question asked, on one line and shortened (None before anything was asked)."""
    title = " ".join((question or "").split())
    if len(title) > TITLE_LENGTH:
        title = title[:TITLE_LENGTH - 1].rstrip() + "…"
    return {"id": row.id, "created_at": display_datetime(row.created_at), "title": title or None,
            "last_at": display_datetime(last_at or row.created_at)}


def create(db, user_id):
    dashboard.staff(db, user_id)
    row = store.add_conversation(db, user_id)
    audit.record(db, "assistant.conversation_created", actor_id=user_id)
    db.commit()
    return conversation_view(row)


def listing(db, user_id, limit, offset):
    dashboard.staff(db, user_id)
    return {
        "items": [
            conversation_view(row, last_at, question)
            for row, last_at, question in store.conversations(db, user_id, limit, offset)
        ],
        "limit": limit,
        "offset": offset,
    }


def history(db, user_id, identifier, limit=50, before_id=None):
    owned(db, user_id, identifier)
    rows = store.messages(db, identifier, limit, before_id)
    cards = assistant_actions.for_messages(db, user_id, rows)
    stopped = store.stopped_message_ids(db, identifier)
    items = []
    for message in rows:
        visible = references_visible(db, user_id, message.references)
        items.append({
            "id": message.id,
            "role": message.role,
            "content": message.content if message.role == "user" or visible else
                "Access to the referenced records changed. Ask about your current assignments.",
            "references": [ref for ref in message.references if ref.get("type") not in {"attachment", "result"}] if visible else [],
            "attachments": [ref for ref in message.references if ref.get("type") == "attachment"] if visible else [],
            "results": [ref for ref in message.references if ref.get("type") == "result"] if visible else [],
            "actions": cards.get(message.id, []) if visible else [],
            "stopped": message.role == "user" and message.id in stopped,
            "created_at": display_datetime(message.created_at),
        })
    return {
        "items": items,
        "latest_job_id": (
            latest.id if (latest := store.latest_job(db, identifier)) else None
        ),
        "pending_job_id": (
            active.id if (active := store.active_job(db, identifier)) else None
        ),
        "limit": limit,
        "next_before_id": rows[0].id if len(rows) == limit else None,
    }


def enqueue(db, user_id, identifier, payload, key):
    owned(db, user_id, identifier, lock=True)
    prior = store.receipt(db, identifier, key)
    if prior:
        if prior.deleted_at is not None or prior.content != payload.content:
            raise jobs.JobError(409, "Request key reserved for another message")
        # The job records the message ID, never its raw text.
        job = job_store.by_key(
            db, user_id, None, jobs.digest(f"assistant:{identifier}:{key}")
        )
        if job is None:
            raise jobs.JobError(409, "Message job unavailable")
        return {"id": job.id, "status": job.status, "replayed": True}
    if store.active_job(db, identifier):
        raise jobs.JobError(
            409, "Wait for the current response before sending another message"
        )
    settings = ai_models.applied(db, get_settings())
    if not configured(settings):
        raise jobs.JobError(
            503, "Configure the server-side Alibaba model and credentials"
        )
    message = store.add_message(
        db,
        conversation_id=identifier,
        role="user",
        content=payload.content,
        idempotency_key=key,
        references=[],
    )
    snapshot = AssistantSnapshot(
        conversation_id=identifier,
        message_id=message.id,
        model=settings.llm_model,
        base_url=settings.llm_base_url,
        temperature=settings.llm_temperature,
        max_tokens=min(settings.llm_max_tokens, 2000),
        timeout_seconds=settings.scorecard_timeout_seconds,
    )
    job, created = job_store.insert_once(
        db,
        {
            "requested_by_id": user_id,
            "vacancy_id": None,
            "application_id": None,
            "task_type": "assistant.chat",
            "payload": snapshot.model_dump(),
            "payload_hash": jobs.digest(str(message.id)),
            "idempotency_hash": jobs.digest(f"assistant:{identifier}:{key}"),
            "status": "queued",
            "attempts": 0,
            "max_attempts": min(settings.job_max_attempts, 3),
            "available_at": job_store.clock(db),
        },
    )
    audit.job_event(db, job, "job.enqueued")
    db.commit()
    return {"id": job.id, "status": job.status, "replayed": not created}


def stop(db, user_id, identifier):
    """Stop the requester's own unanswered chat job. If the answer was saved first, it is kept."""
    job = job_store.get(db, identifier, lock=True)
    if (
        job is None
        or job.task_type != "assistant.chat"
        or job.requested_by_id != user_id
    ):
        raise jobs.JobError(404, "Job not found")
    owned(db, user_id, job.payload.get("conversation_id"))
    jobs.cancel(db, job)
    db.commit()
    return job_status(db, user_id, identifier)


def job_status(db, user_id, identifier):
    job = job_store.get(db, identifier)
    if (
        job is None
        or job.task_type != "assistant.chat"
        or job.requested_by_id != user_id
    ):
        raise jobs.JobError(404, "Job not found")
    owned(db, user_id, job.payload.get("conversation_id"))
    result = job_store.result(db, job.id)
    data = (
        AssistantResult.model_validate(result.data).model_dump()
        if result and job.status == "succeeded"
        else None
    )
    if data and not references_visible(db, user_id, [*data["references"], *data["attachments"], *data["results"]]):
        data = {
            "answer": "Access to the referenced records changed. Ask about your current assignments.",
            "references": [],
            "attachments": [],
            "results": [],
        }
    return {
        "id": job.id,
        "status": job.status,
        "failure_reason": jobs.FAILURE_MESSAGES.get(job.failure_code),
        "stopped": job.failure_code == "cancelled",
        "result": data,
        "tool_calls": [
            {
                "name": t.tool_name,
                "attempt": t.attempt,
                "status": t.status,
                "duration_ms": t.duration_ms,
            }
            for t in store.tool_calls(db, job.id)
        ],
        **llm_calls.summary(db, job.id),
    }


MAX_LIST_ITEMS = 25


def bounded(value, depth=0):
    if isinstance(value, str):
        return value[:1500]
    if depth > 7:
        return {"truncated": True}
    if isinstance(value, list):
        # Matches the largest tool page (25) so a requested page is never silently shortened,
        # which would make next_offset skip records.
        return [bounded(v, depth + 1) for v in value[:MAX_LIST_ITEMS]] + (
            [{"truncated": True}] if len(value) > MAX_LIST_ITEMS else []
        )
    if isinstance(value, dict):
        return {k: bounded(v, depth + 1) for k, v in list(value.items())[:30]}
    return value


def process(context, snapshot, *, provider=None):
    context.check()
    with context.data_sessions() as db:
        store.prepare_read(
            db, max(1, min(5000, int((context.deadline - time.monotonic()) * 1000)))
        )
        job = job_store.get(db, context.llm_recorder.lease.job_id)
        user_id = job.requested_by_id
        owned(db, user_id, snapshot.conversation_id)
        message = store.message(db, snapshot.message_id)
        if message is None or message.conversation_id != snapshot.conversation_id:
            raise jobs.JobError(404, "Message unavailable")
        rows = store.messages(db, snapshot.conversation_id, 5, before_id=message.id + 1)
        history = [
            {"role": m.role, "content": m.content[:3000]}
            for m in rows
            if m.role == "user" or references_visible(db, user_id, m.references)
        ]
    position = 0

    def propose(name, values):
        args = ACTION_CONTRACTS[name][0].model_validate(values)
        with context.data_sessions() as db:
            store.prepare_read(
                db, max(1, min(5000, int((context.deadline - time.monotonic()) * 1000)))
            )
            owned(db, user_id, snapshot.conversation_id)
            try:
                value, refs, proposal = assistant_actions.propose(db, user_id, name, args)
            except assistant_actions.Unavailable as reason:
                # Server-authored reasons only; the model relays them instead of guessing.
                return {"error": "action_unavailable", "reason": str(reason)}
            return {"data": value, "references": refs, "proposal": proposal}

    def execute(name, values):
        nonlocal position
        context.check()
        position += 1
        started = time.monotonic()
        status = "succeeded"
        try:
            if name in ACTION_CONTRACTS:
                return propose(name, values)
            args = CONTRACTS[name][0].model_validate(values)
            with context.data_sessions() as db:
                store.prepare_read(
                    db,
                    max(
                        1, min(5000, int((context.deadline - time.monotonic()) * 1000))
                    ),
                )
                owned(db, user_id, snapshot.conversation_id)
                value, refs = assistant_reads.read(db, user_id, name, args)
                result = {"data": bounded(value), "references": refs}
                if len(json.dumps(result, default=str)) > 18000:
                    result = {
                        "truncated": True,
                        "notice": "Result exceeds context limit. Ask about a narrower record or use the source link.",
                        "references": refs,
                    }
                return result
        except (
            jobs.JobError,
            documents.DocumentError,
            vacancies.VacancyError,
            SQLAlchemyError,
            ValueError,
            KeyError,
        ):
            status = "denied"
            return {
                "error": "unavailable",
                "notice": "Record unavailable or arguments invalid. Choose an authorised record.",
            }
        finally:
            with context.data_sessions() as db:
                # No arguments, raw data or provider content are stored in tool audit receipts.
                store.tool_call(
                    db,
                    job_id=context.llm_recorder.lease.job_id,
                    attempt=context.attempt,
                    position=position,
                    tool_name=name,
                    status=status,
                    duration_ms=max(0, int((time.monotonic() - started) * 1000)),
                )
                db.commit()

    return staff_assistant.run(context, snapshot, history, execute, provider=provider)


def finish(db, job, data):
    snapshot = AssistantSnapshot.model_validate(job.payload)
    owned(db, job.requested_by_id, snapshot.conversation_id)
    result = AssistantResult.model_validate(data)
    saved = [*result.references, *[ref.model_dump() for ref in [*result.attachments, *result.results]]]
    if not references_visible(db, job.requested_by_id, saved):
        raise jobs.JobError(409, "Referenced access changed")
    proposals = [action.model_dump(mode="json") for action in result.actions]
    if not all(assistant_actions.visible(db, job.requested_by_id, item) for item in proposals):
        raise jobs.JobError(409, "Referenced access changed")
    if store.answer_for_job(db, job.id) is None:
        message = store.add_message(
            db,
            conversation_id=snapshot.conversation_id,
            job_id=job.id,
            role="assistant",
            content=result.answer,
            references=saved,
        )
        assistant_actions.save(db, job.requested_by_id, snapshot.conversation_id, message.id, proposals)
        audit.record(
            db, "assistant.answered", actor_id=job.requested_by_id, job_id=job.id
        )
    return result.model_dump()
