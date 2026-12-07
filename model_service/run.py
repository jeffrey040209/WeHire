"""Start native inference on a Docker-reachable private port; no document processing."""
import os
import uvicorn
from app.config import Settings
from app.main import create_app


def main():
    # Disable telemetry; model downloads still require internet on first launch.
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    settings = Settings()
    uvicorn.run(create_app(settings), host="0.0.0.0", port=8020,
                workers=1, access_log=False, log_level="warning")


if __name__ == "__main__":
    main()
