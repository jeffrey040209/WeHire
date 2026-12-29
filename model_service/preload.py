"""Download the embedding and reranker weights into HF_HOME at image build time (PRELOAD_MODELS=true)."""
import os
from huggingface_hub import snapshot_download


def main():
    for model in (os.environ["EMBEDDING_MODEL"], os.environ["RERANK_MODEL"]):
        snapshot_download(model)


if __name__ == "__main__":
    main()
