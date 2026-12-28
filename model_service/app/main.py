"""Private authenticated endpoints. Run one process; no reload/model replication."""
import asyncio
import hmac
import threading
from contextlib import asynccontextmanager
from typing import Literal
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from app.config import Settings


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class EmbedRequest(Contract):
    model: str
    dimensions: int
    input_type: Literal["document", "query"]
    texts: list[str] = Field(min_length=1, max_length=32)


class RankRequest(Contract):
    model: str
    query: str = Field(min_length=1, max_length=4000)
    passages: list[str] = Field(max_length=100)


def create_app(settings=None, engine_factory=None):
    settings = settings or Settings()
    lock = threading.Lock()

    @asynccontextmanager
    async def lifespan(app):
        factory = engine_factory
        if factory is None:
            from app.engine import QwenEngine
            factory = QwenEngine
        app.state.engine = await asyncio.to_thread(factory, settings)
        yield
        app.state.engine = None

    app = FastAPI(title="WeHire private local models", lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def bounded_body(request, call_next):
        # Bound streamed requests before JSON decoding. This service is not a public upload API.
        if request.method == "POST":
            body = bytearray()
            async for chunk in request.stream():
                body.extend(chunk)
                if len(body) > 1048576:
                    return JSONResponse({"detail": "Request too large"}, status_code=413)
            request._body = bytes(body)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request, error):
        return JSONResponse({"detail": "Invalid model request"}, status_code=422)

    def authenticate(authorization: str = Header(default="")):
        expected = "Bearer " + settings.local_model_api_key.get_secret_value()
        if not hmac.compare_digest(authorization.encode(), expected.encode()):
            raise HTTPException(401, "Invalid service credentials")

    def execute(operation, *args):
        # One inference at a time; requests that arrive meanwhile queue for their turn (endpoints run in
        # worker threads, so waiting blocks only that request), and give up as "busy" after the wait limit.
        wait = settings.local_model_queue_seconds
        if not lock.acquire(blocking=wait > 0, timeout=wait if wait > 0 else -1):
            raise HTTPException(503, "Model service busy; retry later")
        try:
            return operation(*args)
        except ValueError:
            raise HTTPException(422, "Model input exceeds limits or is invalid") from None
        except Exception:
            raise HTTPException(503, "Local model inference failed") from None
        finally:
            lock.release()

    @app.get("/health", dependencies=[Depends(authenticate)])
    def health():
        return {"status": "ok", "device": app.state.engine.device,
                "embedding_model": settings.embedding_model, "rerank_model": settings.rerank_model}

    @app.post("/embed", dependencies=[Depends(authenticate)])
    def embed(payload: EmbedRequest):
        if payload.model != settings.embedding_model or payload.dimensions != settings.embedding_dimensions:
            raise HTTPException(409, "Embedding configuration mismatch")
        if any(not text.strip() or len(text) > 32000 for text in payload.texts):
            raise HTTPException(422, "Invalid text length")
        return execute(app.state.engine.embed, payload.texts, payload.input_type)

    @app.post("/rerank", dependencies=[Depends(authenticate)])
    def rerank(payload: RankRequest):
        if payload.model != settings.rerank_model:
            raise HTTPException(409, "Reranker configuration mismatch")
        if any(not text.strip() or len(text) > 32000 for text in payload.passages):
            raise HTTPException(422, "Invalid passage length")
        return execute(app.state.engine.rank, payload.query, payload.passages)

    return app
