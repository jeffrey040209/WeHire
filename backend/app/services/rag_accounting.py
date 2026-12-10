"""Short independent accounting transactions, without text or secrets."""
import math
from app.crud import library as store
from app.services.document_processing import ProcessingError
from app.services import jobs
from app.workers import handlers


def validate_vectors(vectors, count, dimensions):
    if len(vectors) != count or dimensions is None:
        raise ProcessingError("rag_invalid_vectors")
    for vector in vectors:
        if (len(vector) != dimensions or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in vector)
                or not any(v != 0 for v in vector)):
            raise ProcessingError("rag_invalid_vectors")
    return vectors


def call_embedding(provider, texts, profile, context, actor_id, *, input_type="document", purpose=None):
    recorder = getattr(context, "llm_recorder", None)
    lease = recorder.lease if recorder else None
    with context.data_sessions() as db:
        if lease:
            owned, _ = jobs.owned(db, lease)
            if owned is None:
                raise handlers.LeaseLost()
        row = store.create_call(db, actor_id=actor_id, job_id=lease.job_id if lease else None,
            attempt=lease.attempt if lease else None, purpose=purpose or ("index" if lease else "query"),
            provider=profile["provider"], model=profile["model"], status="started")
        identifier = row.id
        db.commit()
    response = None
    error = None
    try:
        context.check()
        operation = getattr(provider, "embed_query", provider.embed) if input_type == "query" else provider.embed
        response = operation(texts, context=context)
        # Usage is retained even if validation/cancellation later fails.
        validate_vectors(response.vectors, len(texts), profile["dimensions"])
        context.check()
        return response.vectors
    except (handlers.LeaseLost, handlers.WorkerStopping, handlers.TaskTimedOut, handlers.TransientTaskError):
        error = "rag_embedding_failed"
        raise
    except ProcessingError as failure:
        error = failure.code
        raise
    except Exception:
        error = "rag_embedding_failed"
        raise ProcessingError(error) from None
    except BaseException:
        error = "rag_embedding_failed"
        raise
    finally:
        def count(value): return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None
        with context.data_sessions() as db:
            row = store.call(db, identifier)
            store.change(row, status="interrupted" if row.status == "interrupted" else "failed" if error else "completed", error_code=error,
                input_tokens=count(getattr(response, "input_tokens", None)),
                total_tokens=count(getattr(response, "total_tokens", None)))
            db.commit()
