"""Private local Qwen adapters; original protocols remain usable by test/providers."""
from dataclasses import dataclass
from typing import Protocol
from app.services import local_model_client
from app.services.document_processing import ProcessingError
from app.workers import handlers


@dataclass(frozen=True)
class EmbeddingResponse:
    vectors: list[list[float]]
    input_tokens: int | None = None
    total_tokens: int | None = None


class EmbeddingProvider(Protocol):
    def embed(self, texts: list[str], *, context) -> EmbeddingResponse: ...


class RerankingProvider(Protocol):
    def rank(self, query: str, passages: list[str], *, context) -> list[int]: ...


class LocalQwenEmbedding:
    def __init__(self, settings, *, transport=None):
        self.settings = settings
        self.client = local_model_client.LocalModelClient(settings, transport=transport)

    def _embed(self, texts, input_type, context):
        data = self.client.request("/embed", {"model": self.settings.embedding_model,
            "dimensions": self.settings.embedding_dimensions, "texts": texts, "input_type": input_type}, context)
        if data.get("model") != self.settings.embedding_model or data.get("dimensions") != self.settings.embedding_dimensions:
            raise ProcessingError("rag_invalid_vectors")
        vectors = data.get("vectors")
        if not isinstance(vectors, list) or any(not isinstance(row, list) for row in vectors):
            raise ProcessingError("rag_invalid_vectors")
        return EmbeddingResponse(vectors=vectors, input_tokens=data.get("input_tokens"), total_tokens=data.get("total_tokens"))

    def embed(self, texts, *, context):
        return self._embed(texts, "document", context)

    def embed_query(self, texts, *, context):
        return self._embed(texts, "query", context)


class LocalQwenReranker:
    def __init__(self, settings, *, transport=None):
        self.settings = settings
        self.client = local_model_client.LocalModelClient(settings, transport=transport)

    def rank(self, query, passages, *, context):
        if not passages:
            return []
        try:
            data = self.client.request("/rerank", {"model": self.settings.rerank_model,
                "query": query, "passages": passages}, context)
        except handlers.TransientTaskError:
            # Retrieval is synchronous: expose a safe domain error, not provider exceptions.
            raise ProcessingError("rag_embedding_failed") from None
        order = data.get("order")
        if (data.get("model") != self.settings.rerank_model or not isinstance(order, list)
                or any(type(i) is not int for i in order) or len(order) != len(passages)
                or set(order) != set(range(len(passages)))):
            raise ProcessingError("rag_invalid_vectors")
        context.check()
        return order


def local_configured(settings):
    return bool(settings.local_model_api_key and len(settings.local_model_api_key.get_secret_value()) >= 32
                and local_model_client.valid_endpoint(settings.local_model_base_url))


def embedding_provider(settings) -> EmbeddingProvider | None:
    return LocalQwenEmbedding(settings) if settings.embedding_provider == "local_qwen" and local_configured(settings) else None


def reranking_provider(settings) -> RerankingProvider | None:
    return LocalQwenReranker(settings) if settings.rerank_provider == "local_qwen" and local_configured(settings) else None


def profile(settings):
    return {
        "provider": settings.embedding_provider,
        "model": settings.embedding_model,
        "dimensions": settings.embedding_dimensions,
        "tokenizer": "cl100k_base",
        "chunk_size": settings.rag_chunk_size,
        "chunk_overlap": settings.rag_chunk_overlap,
    }


def embedding_configured(settings):
    return bool(settings.embedding_provider and settings.embedding_model and settings.embedding_dimensions)
