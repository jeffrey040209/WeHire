# Images for the WeHire API and the screening worker (same image, different command).
#   dev:  local docker compose (compose.yaml sets target: dev). Source is mounted and auto-reloads.
#   prod: staging and production. docker build --target prod -t wehire-backend backend
#         API:        default command (uvicorn, no reload). Set WEB_CONCURRENCY for more API processes.
#         Worker:     python -m app.workers.process_jobs        (health: python -m app.workers.healthcheck)
#         Migrations: alembic upgrade head                      First admin: python -m scripts.seed_admin
FROM python:3.12-slim-bookworm AS base
COPY --from=ghcr.io/astral-sh/uv:0.13.8 /uv /uvx /usr/local/bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    PATH="/opt/venv/bin:$PATH" \
    TIKTOKEN_CACHE_DIR=/opt/tiktoken-cache

WORKDIR /workspace/backend
COPY pyproject.toml uv.lock ./


FROM base AS dev
# Local development image. Dependencies live outside the source bind mounts.
RUN uv sync --locked
RUN python -c "import tiktoken; tiktoken.get_encoding('cl100k_base')"
COPY . .

EXPOSE 8012
CMD ["uv", "run", "--locked", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8012", "--reload", "--reload-dir", "app", "--no-proxy-headers"]


FROM base AS prod
# No test tools, no reload, code copied in (never mounted), runs as a non-root user.
RUN UV_COMPILE_BYTECODE=1 uv sync --locked --no-dev && rm -rf /root/.cache/uv
# UV_NO_DEV and a writable cache keep `uv run --locked …` (as in the README) working for the non-root user.
ENV UV_NO_DEV=1 \
    UV_CACHE_DIR=/tmp/uv-cache
RUN python -c "import tiktoken; tiktoken.get_encoding('cl100k_base')"
COPY alembic.ini ./
COPY alembic ./alembic
COPY app ./app
COPY scripts ./scripts
RUN useradd --system --uid 10001 --no-create-home wehire
USER wehire

EXPOSE 8012
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=5 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8012/health', timeout=3)"]
# The app reads client IPs itself (TRUSTED_PROXIES), so uvicorn's proxy headers stay off, as in dev.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8012", "--no-proxy-headers"]
