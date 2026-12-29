# WeHire local Qwen service

Run here: `uv sync --locked`, then `uv run --locked python run.py`.
Configuration is read from the shared root `.env`; see root README Step 16.
Models download on first launch outside Git and stay loaded in one native process.
Use Apple MPS if available, otherwise CPU. Do not use multiple Uvicorn workers.

Private bearer-authenticated endpoints: GET `/health`, POST `/embed`, POST `/rerank`.
Do not tunnel port 8020. Docker calls it through `host.docker.internal`.
Reindex earlier documents explicitly. No new migration is needed for this adapter.
Run synthetic tests: `uv run --locked pytest` (no model downloads).

Inference follows the official model cards:
- https://huggingface.co/Qwen/Qwen3-Embedding-0.6B
- https://huggingface.co/Qwen/Qwen3-Reranker-0.6B

No text/credentials/vector logging, hidden retries or external tracing. Initial Hugging Face
model-file downloads need internet; subsequent inference stays local. Reranker relevance is
not an assessment of applicant suitability.

## Docker (staging and production)

`docker build -t wehire-model-service .` builds a CPU image (PyTorch's CPU-only build on Linux, non-root,
`python run.py`, health check on the authenticated `/health`). Add `--build-arg PRELOAD_MODELS=true` to put the
weights inside the image so the server needs no internet, then also set `HF_HUB_OFFLINE=1`.
- Private network only. Backend and worker use `LOCAL_MODEL_BASE_URL=http://model-service:8020` and the same
  `LOCAL_MODEL_API_KEY` (at least 32 characters).
- Without preloading, mount a volume at `/opt/models` so restarts reuse the downloaded weights (about 2.5 GB).
- Memory: both models load in float32, so give the container at least 8 GB. With less it is killed while loading.
- One container, one process: requests queue (see `LOCAL_MODEL_QUEUE_SECONDS`). Loading takes a minute or two on CPU.
