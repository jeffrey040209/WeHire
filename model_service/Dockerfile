# Production image for the private Qwen embedding and reranking service. Runs on CPU.
# Keep it on the private network: only the backend and the worker call it, with LOCAL_MODEL_API_KEY.
#
#   docker build -t wehire-model-service model_service
#   docker build -t wehire-model-service --build-arg PRELOAD_MODELS=true model_service   # weights inside the image
#
# Without PRELOAD_MODELS the first start downloads about 2.5 GB from Hugging Face into /opt/models.
# Mount a volume there so restarts reuse it. With PRELOAD_MODELS=true the server needs no internet;
# then also set HF_HUB_OFFLINE=1.
FROM python:3.12-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.13.8 /uv /uvx /usr/local/bin/

ARG PRELOAD_MODELS=false
ARG EMBEDDING_MODEL=Qwen/Qwen3-Embedding-0.6B
ARG RERANK_MODEL=Qwen/Qwen3-Reranker-0.6B

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    PATH="/opt/venv/bin:$PATH" \
    HF_HOME=/opt/models \
    HF_HUB_DISABLE_TELEMETRY=1 \
    EMBEDDING_MODEL=$EMBEDDING_MODEL \
    RERANK_MODEL=$RERANK_MODEL \
    LOCAL_MODEL_DEVICE=cpu

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

RUN useradd --system --uid 10001 --no-create-home models && mkdir -p /opt/models && chown models /opt/models
COPY preload.py ./
RUN if [ "$PRELOAD_MODELS" = "true" ]; then python preload.py && chown -R models /opt/models; fi
COPY app ./app
COPY run.py healthcheck.py ./

USER models
EXPOSE 8020
# Loading both models takes a minute or two on CPU (longer on the first download), hence the long start period.
HEALTHCHECK --interval=30s --timeout=10s --start-period=600s --retries=3 CMD ["python", "healthcheck.py"]
CMD ["python", "run.py"]
