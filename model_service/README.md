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
