"""Bounded, no-retry HTTP transport to the server-configured private Qwen service."""
import json
import time
from urllib.parse import urlsplit
import httpx
from app.services.document_processing import ProcessingError
from app.workers import handlers


def valid_endpoint(value):
    try:
        url = urlsplit(value)
        return bool(url.scheme in {"http", "https"} and url.hostname and not url.username
                    and not url.password and not url.query and not url.fragment
                    and url.path in {"", "/"} and url.port is not None)
    except ValueError:
        return False


class LocalModelClient:
    def __init__(self, settings, *, transport=None):
        self.settings = settings
        self.transport = transport

    def request(self, path, payload, context):
        context.check()
        if not valid_endpoint(self.settings.local_model_base_url) or not self.settings.local_model_api_key:
            raise ProcessingError("rag_embedding_failed")
        remaining = getattr(context, "deadline", time.monotonic() + self.settings.local_model_timeout_seconds) - time.monotonic()
        if remaining <= 0:
            raise handlers.TaskTimedOut()
        timeout = min(remaining, self.settings.local_model_timeout_seconds)
        try:
            with httpx.Client(timeout=timeout, transport=self.transport, trust_env=False,
                              follow_redirects=False) as client:
                with client.stream("POST", self.settings.local_model_base_url.rstrip("/") + path,
                    headers={"Authorization": "Bearer " + self.settings.local_model_api_key.get_secret_value()},
                    json=payload) as response:
                    if response.status_code == 429 or response.status_code >= 500:
                        raise handlers.TransientTaskError()
                    if response.status_code != 200:
                        raise ProcessingError("rag_embedding_failed")
                    content = bytearray()
                    for chunk in response.iter_bytes():
                        content.extend(chunk)
                        if len(content) > 2000000:
                            raise ProcessingError("rag_invalid_vectors")
                        # Returned usage is captured by the caller before final cancellation checks.
                        if time.monotonic() >= getattr(context, "deadline", float("inf")):
                            raise handlers.TaskTimedOut()
            data = json.loads(content)
            if not isinstance(data, dict):
                raise ValueError()
            return data
        except (httpx.TimeoutException, httpx.TransportError):
            raise handlers.TransientTaskError() from None
        except (ValueError, TypeError):
            raise ProcessingError("rag_embedding_failed") from None
