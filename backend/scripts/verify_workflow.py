"""Run mocked workflow checks in Compose against a newly created, retained test database.

From backend/: uv run --locked python -m scripts.verify_workflow [--suite pipeline]
No existing database, schema, volume or running application is reset or removed.
"""

import argparse
import os
from pathlib import Path
import secrets
import subprocess
from app.db.session import get_database_url


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=("all", "pipeline"), default="all")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    name = "wehire_verify_" + secrets.token_hex(8)
    subprocess.run(
        [
            "docker",
            "compose",
            "exec",
            "-T",
            "postgres",
            "sh",
            "-c",
            'createdb -U "$POSTGRES_USER" -T template0 --locale=C "$1"',
            "sh",
            name,
        ],
        cwd=root,
        check=True,
    )
    url = get_database_url().set(host="postgres", port=5432, database=name)
    env = {**os.environ, "TEST_DATABASE_URL": url.render_as_string(hide_password=False)}
    print(
        f"Created NEW test database: {name}. Retained afterward for inspection; never reset/reuse it.",
        flush=True,
    )
    command = [
        "docker",
        "compose",
        "run",
        "--rm",
        "--no-deps",
        "-e",
        "TEST_DATABASE_URL",
        "-e",
        "RECRUITMENT_AUTOMATION_ENABLED=false",
        "-e",
        "CANDIDATE_DISCOVERY_ENABLED=false",
        "-e",
        "LOCAL_QWEN_LIVE_TESTS=false",
        # Tests provide synthetic adapters/credentials. Never forward real research/chat secrets.
        "-e",
        "DASHSCOPE_API_KEY=",
        "-e",
        "LLM_API_KEY=",
        "-e",
        "TAVILY_API_KEY=",
        "-e",
        "EMBEDDING_PROVIDER=",
        "-e",
        "EMBEDDING_MODEL=",
        "-e",
        "EMBEDDING_DIMENSIONS=",
        "-e",
        "RERANK_PROVIDER=",
        "-e",
        "RERANK_MODEL=",
        "-e",
        "RAG_RERANK_ENABLED=false",
        "-e",
        "LOCAL_MODEL_API_KEY=",
        "backend",
        "uv",
        "run",
        "--locked",
        "python",
        "-m",
        "pytest",
    ]
    if args.suite == "pipeline":
        command += [
            "tests/test_graph_contracts.py",
            "tests/test_workflow_acceptance.py",
            "tests/test_pipeline.py",
            "tests/test_jobs_postgresql.py",
        ]
    command += ["-q", "-rs"]
    raise SystemExit(subprocess.run(command, cwd=root, env=env).returncode)


if __name__ == "__main__":
    main()
