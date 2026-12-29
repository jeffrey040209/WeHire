"""Container health check: the service answers its authenticated /health. Exit 0 when healthy."""
import os
import sys
import urllib.request


def main():
    request = urllib.request.Request("http://127.0.0.1:8020/health",
        headers={"Authorization": "Bearer " + os.environ.get("LOCAL_MODEL_API_KEY", "")})
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return 0 if response.status == 200 else 1
    except OSError:
        return 1


if __name__ == "__main__":
    sys.exit(main())
